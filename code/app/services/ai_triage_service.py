"""
CLINK â€” AI Triage Service
Handles symptom analysis, urgency classification, and specialist recommendation.
Uses a scikit-learn Random Forest classifier (see evaluate.py for the comparison).
"""
import os
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import LabelEncoder
import re

# Disease â†’ specialist mapping
SPECIALIST_MAP = {
    'Fungal infection': 'Dermatologist',
    'Allergy': 'Allergist',
    'GERD': 'Gastroenterologist',
    'Chronic cholestasis': 'Hepatologist',
    'Drug Reaction': 'Allergist',
    'Peptic ulcer diseae': 'Gastroenterologist',
    'AIDS': 'Infectious Disease Specialist',
    'Diabetes': 'Endocrinologist',
    'Gastroenteritis': 'Gastroenterologist',
    'Bronchial Asthma': 'Pulmonologist',
    'Hypertension': 'Cardiologist',
    'Migraine': 'Neurologist',
    'Cervical spondylosis': 'Orthopedic Surgeon',
    'Paralysis (brain hemorrhage)': 'Neurologist',
    'Jaundice': 'Hepatologist',
    'Malaria': 'Infectious Disease Specialist',
    'Chicken pox': 'Infectious Disease Specialist',
    'Dengue': 'Infectious Disease Specialist',
    'Typhoid': 'Infectious Disease Specialist',
    'hepatitis A': 'Hepatologist',
    'Hepatitis B': 'Hepatologist',
    'Hepatitis C': 'Hepatologist',
    'Hepatitis D': 'Hepatologist',
    'Hepatitis E': 'Hepatologist',
    'Alcoholic hepatitis': 'Hepatologist',
    'Tuberculosis': 'Pulmonologist',
    'Common Cold': 'General Practitioner',
    'Pneumonia': 'Pulmonologist',
    'Dimorphic hemmorhoids(piles)': 'General Surgeon',
    'Heart attack': 'Cardiologist',
    'Varicose veins': 'Vascular Surgeon',
    'Hypothyroidism': 'Endocrinologist',
    'Hyperthyroidism': 'Endocrinologist',
    'Hypoglycemia': 'Endocrinologist',
    'Osteoarthristis': 'Rheumatologist',
    'Arthritis': 'Rheumatologist',
    # Spelled exactly as in dataset.csv (including the typo) so the lookup matches.
    '(vertigo) Paroymsal  Positional Vertigo': 'ENT Specialist',
    'Acne': 'Dermatologist',
    'Urinary tract infection': 'Urologist',
    'Psoriasis': 'Dermatologist',
    'Impetigo': 'Dermatologist',
}

# Red-flag symptoms always make a case URGENT, whatever the model predicts and
# whatever the symptom's severity weight in Symptom-severity.csv. The weights
# come from the dataset and some danger signs score low there (for example
# weakness_of_one_body_side = 4, slurred_speech = 4, altered_sensorium = 2),
# so a weight threshold alone would send possible strokes to a routine slot.
RED_FLAGS = {
    'weakness_of_one_body_side': 'Possible stroke: weakness on one side of the body',
    'slurred_speech': 'Possible stroke: slurred speech',
    'altered_sensorium': 'Confusion or reduced awareness',
    'coma': 'Loss of consciousness',
    'breathlessness': 'Difficulty breathing',
    'chest_pain': 'Chest pain',
    'blood_in_sputum': 'Coughing up blood',
    'stomach_bleeding': 'Possible internal (stomach) bleeding',
    'acute_liver_failure': 'Signs of acute liver failure',
}

def build_model():
    """The classifier the app uses. evaluate.py tests this same setup."""
    return RandomForestClassifier(n_estimators=100, random_state=42)


# Severity weight at or above which a symptom makes the case urgent.
SEVERITY_URGENT_THRESHOLD = 6


class AITriageService:
    """AI-based symptom analysis using a Random Forest classifier."""

    _model = None
    _label_encoder = None
    _model_dir = os.path.join(os.path.dirname(__file__), '..', 'ai')

    @classmethod
    def _get_model_path(cls):
        return os.path.join(cls._model_dir, 'model.pkl')

    @classmethod
    def _get_encoder_path(cls):
        return os.path.join(cls._model_dir, 'label_encoder.pkl')

    @classmethod
    def train_model(cls):
        """
        Train the Random Forest model on the symptom dataset and parse additional metadata.
        """

        data2_dir = os.path.join(cls._model_dir, 'data2')
        dataset_path = os.path.join(data2_dir, 'dataset.csv')
        desc_path = os.path.join(data2_dir, 'symptom_Description.csv')
        prec_path = os.path.join(data2_dir, 'symptom_precaution.csv')
        sev_path = os.path.join(data2_dir, 'Symptom-severity.csv')

        if not os.path.exists(dataset_path):
            print(f"[AI] Error: Dataset not found at {dataset_path}")
            return None, None

        # 1. Train Model
        df = pd.read_csv(dataset_path)
        
        symptoms_set = set()
        for col in df.columns[1:]:
            unique_vals = df[col].dropna().unique()
            for val in unique_vals:
                val_str = str(val).strip()
                if val_str and val_str.lower() != 'nan':
                    clean_symp = re.sub(r'\s+', '_', val_str.lower())
                    symptoms_set.add(clean_symp)
        symptom_cols = sorted(list(symptoms_set))
        
        encoded_data = []
        for idx, row in df.iterrows():
            row_symptoms = []
            for val in row[1:].dropna():
                val_str = str(val).strip()
                if val_str and val_str.lower() != 'nan':
                    row_symptoms.append(re.sub(r'\s+', '_', val_str.lower()))
            
            encoded_row = {s: 1 if s in row_symptoms else 0 for s in symptom_cols}
            encoded_row['prognosis'] = str(row['Disease']).strip()
            encoded_data.append(encoded_row)
        
        processed_df = pd.DataFrame(encoded_data)

        X = processed_df[symptom_cols].values
        y = processed_df['prognosis'].values

        le = LabelEncoder()
        y_encoded = le.fit_transform(y)

        # Train on all rows. Accuracy is NOT measured here: the dataset is full
        # of duplicate rows, so a random split here would test on rows the
        # model has already seen. Run evaluate.py for honest numbers.
        model = build_model()
        model.fit(X, y_encoded)

        os.makedirs(cls._model_dir, exist_ok=True)
        joblib.dump(model, cls._get_model_path(), compress=3)
        joblib.dump(le, cls._get_encoder_path())
        joblib.dump(symptom_cols, os.path.join(cls._model_dir, 'feature_names.pkl'))

        # 1b. Build per-disease known symptom profiles (for per-prediction match confidence)
        disease_profiles = {}
        for _, row in df.iterrows():
            disease = str(row['Disease']).strip()
            symptoms = frozenset(
                re.sub(r'\s+', '_', str(v).strip().lower())
                for v in row[1:].dropna()
                if str(v).strip().lower() != 'nan'
            )
            disease_profiles.setdefault(disease, set()).add(symptoms)
        disease_profiles = {k: list(v) for k, v in disease_profiles.items()}
        joblib.dump(disease_profiles, os.path.join(cls._model_dir, 'disease_symptom_profiles.pkl'))

        # 2. Parse Descriptions
        descriptions = {}
        if os.path.exists(desc_path):
            desc_df = pd.read_csv(desc_path)
            for _, row in desc_df.iterrows():
                disease = str(row['Disease']).strip()
                desc = str(row['Description']).strip()
                descriptions[disease] = desc
        joblib.dump(descriptions, os.path.join(cls._model_dir, 'descriptions.pkl'))

        # 3. Parse Precautions
        precautions = {}
        if os.path.exists(prec_path):
            prec_df = pd.read_csv(prec_path)
            for _, row in prec_df.iterrows():
                disease = str(row['Disease']).strip()
                precs = [str(p).strip().capitalize() for p in row[1:].dropna() if str(p).strip()]
                precautions[disease] = precs
        joblib.dump(precautions, os.path.join(cls._model_dir, 'precautions.pkl'))

        # 4. Parse Severities
        severities = {}
        if os.path.exists(sev_path):
            sev_df = pd.read_csv(sev_path)
            for _, row in sev_df.iterrows():
                symp = str(row['Symptom']).strip()
                clean_symp = re.sub(r'\s+', '_', symp.lower())
                weight = row['weight']
                try:
                    severities[clean_symp] = int(weight)
                except ValueError:
                    pass
        joblib.dump(severities, os.path.join(cls._model_dir, 'severities.pkl'))

        cls._model = model
        cls._label_encoder = le
        print(f"[AI] Model trained. Classes: {len(le.classes_)}, Features: {len(symptom_cols)}. "
              f"Run evaluate.py for accuracy.")
        return model, le

    @classmethod
    def load_model(cls):
        """Load the trained model from disk."""
        model_path = cls._get_model_path()
        encoder_path = cls._get_encoder_path()

        if os.path.exists(model_path) and os.path.exists(encoder_path):
            cls._model = joblib.load(model_path)
            cls._label_encoder = joblib.load(encoder_path)
            return True
        return False

    @classmethod
    def ensure_model(cls):
        """Ensure model is loaded; train if not available."""
        if cls._model is None:
            if not cls.load_model():
                cls.train_model()

    @classmethod
    def predict(cls, symptoms_list):
        """
        Predict urgency, specialist, description, and precautions from a list of symptom names.
        """
        cls.ensure_model()

        # Load metadata
        feature_path = os.path.join(cls._model_dir, 'feature_names.pkl')
        feature_names = joblib.load(feature_path) if os.path.exists(feature_path) else []
        
        sev_path = os.path.join(cls._model_dir, 'severities.pkl')
        severities = joblib.load(sev_path) if os.path.exists(sev_path) else {}

        desc_path = os.path.join(cls._model_dir, 'descriptions.pkl')
        descriptions = joblib.load(desc_path) if os.path.exists(desc_path) else {}

        prec_path = os.path.join(cls._model_dir, 'precautions.pkl')
        precautions = joblib.load(prec_path) if os.path.exists(prec_path) else {}

        # Build feature vector and calculate max severity
        features = np.zeros(len(feature_names))
        max_severity = 0
        
        for symptom in symptoms_list:
            symptom_clean = re.sub(r'\s+', '_', symptom.strip().lower())
            
            if symptom_clean in feature_names:
                idx = feature_names.index(symptom_clean)
                features[idx] = 1
                
            # Track severity for dynamic urgency (use 0 if missing)
            sev = severities.get(symptom_clean, 0)
            if sev > max_severity:
                max_severity = sev

        # Predict
        prediction = cls._model.predict([features])[0]
        disease = cls._label_encoder.inverse_transform([prediction])[0]

        # Urgency is rule-based, not predicted by the model: any red-flag
        # symptom, or any symptom with a high severity weight, makes it urgent.
        red_flags = cls.find_red_flags(symptoms_list)
        urgent = bool(red_flags) or max_severity >= SEVERITY_URGENT_THRESHOLD
        urgency = 'urgent' if urgent else 'non-urgent'
        
        # Fallback to general practitioner if no specialist maps
        specialist = SPECIALIST_MAP.get(disease, 'General Practitioner')
        desc = descriptions.get(disease, 'No description available.')
        precs = precautions.get(disease, [])
        match_confidence = cls.get_match_confidence(symptoms_list, disease)

        return {
            'urgencyLevel': urgency,
            'recommendedSpecialist': specialist,
            'predictedCondition': disease,
            'description': desc,
            'precautions': precs,
            'matchConfidence': match_confidence,
            'redFlags': red_flags,
        }

    @staticmethod
    def find_red_flags(symptoms_list):
        """Return the red-flag reasons found in a list of symptom names."""
        found = []
        for symptom in symptoms_list:
            reason = RED_FLAGS.get(re.sub(r'\s+', '_', symptom.strip().lower()))
            if reason and reason not in found:
                found.append(reason)
        return found

    @classmethod
    def get_match_confidence(cls, symptoms_list, predicted_condition):
        """
        Per-prediction confidence signal: how many of the predicted condition's
        known/typical symptoms (from the training data) did the patient
        actually report?

        This is deliberately NOT sklearn's predict_proba(): the training data
        is synthetic and easy to separate (see evaluate.py), so model
        probabilities are overconfident and not an honest per-case signal. This instead picks the closest-matching known
        symptom presentation for the predicted condition and reports the
        overlap, so a sparse or unusual symptom report visibly scores lower.
        """
        profiles_path = os.path.join(cls._model_dir, 'disease_symptom_profiles.pkl')
        if not os.path.exists(profiles_path):
            return None

        profiles = joblib.load(profiles_path)
        candidates = profiles.get(predicted_condition, [])
        if not candidates:
            return None

        reported = {re.sub(r'\s+', '_', s.strip().lower()) for s in symptoms_list}

        best = None
        for profile in candidates:
            profile_set = set(profile)
            matched = reported & profile_set
            if best is None or len(matched) > best['matchedCount']:
                best = {
                    'matchedCount': len(matched),
                    'totalTypical': len(profile_set),
                    'matchedSymptoms': sorted(matched),
                    'missingSymptoms': sorted(profile_set - reported),
                    'extraSymptoms': sorted(reported - profile_set),
                }

        if best is None or best['totalTypical'] == 0:
            return None

        best['coveragePercent'] = round(best['matchedCount'] / best['totalTypical'] * 100, 1)
        return best

    @classmethod
    def get_symptom_list(cls):
        """Return the list of supported symptoms for the UI."""
        return [s.replace('_', ' ').title() for s in cls.get_symptom_codes()]

    @classmethod
    def get_symptom_codes(cls):
        """Return raw symptom codes."""
        feature_path = os.path.join(cls._model_dir, 'feature_names.pkl')
        if os.path.exists(feature_path):
            return joblib.load(feature_path)
        return []
