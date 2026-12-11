"""
CLINK Test Suite - red-flag urgency rules.
Danger signs must always be classified URGENT, even when their severity
weight in Symptom-severity.csv is below the urgency threshold.
"""
import pytest
from app.services.ai_triage_service import AITriageService, RED_FLAGS


@pytest.mark.parametrize('symptom', sorted(RED_FLAGS))
def test_each_red_flag_alone_is_urgent(app, symptom):
    with app.app_context():
        result = AITriageService.predict([symptom])
        assert result['urgencyLevel'] == 'urgent'
        assert RED_FLAGS[symptom] in result['redFlags']


@pytest.mark.parametrize('symptoms', [
    ['weakness_of_one_body_side', 'headache'],      # stroke sign, weight 4
    ['slurred_speech', 'dizziness'],                # stroke sign, weight 4
    ['breathlessness', 'cough', 'fatigue'],         # weight 4
    ['altered_sensorium', 'vomiting'],              # weight 2
])
def test_low_weight_danger_signs_are_urgent(app, symptoms):
    """These were NON-urgent under the severity-weight rule alone."""
    with app.app_context():
        assert AITriageService.predict(symptoms)['urgencyLevel'] == 'urgent'


def test_red_flag_matching_ignores_case_and_spaces(app):
    with app.app_context():
        result = AITriageService.predict(['Weakness of one body side'])
        assert result['urgencyLevel'] == 'urgent'


def test_no_red_flags_for_minor_symptoms(app):
    with app.app_context():
        result = AITriageService.predict(['itching', 'skin_rash'])
        assert result['redFlags'] == []
        assert result['urgencyLevel'] == 'non-urgent'


def test_red_flags_are_not_duplicated():
    flags = AITriageService.find_red_flags(['chest_pain', 'chest pain', 'Chest_Pain'])
    assert flags == [RED_FLAGS['chest_pain']]


def test_every_disease_has_a_specialist():
    """A disease missing from SPECIALIST_MAP silently falls back to a GP."""
    import os
    import pandas as pd
    from app.services.ai_triage_service import SPECIALIST_MAP
    path = os.path.join(os.path.dirname(__file__), '..', 'app', 'ai', 'data2', 'dataset.csv')
    diseases = set(pd.read_csv(path)['Disease'].str.strip())
    assert diseases <= set(SPECIALIST_MAP)


def test_red_flags_cover_symptoms_known_to_the_model(app):
    """Every red-flag key must be a real symptom code, or it can never match."""
    with app.app_context():
        codes = set(AITriageService.get_symptom_codes())
        assert set(RED_FLAGS) <= codes
