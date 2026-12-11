"""
CLINK - honest evaluation of the triage model.

Why this script exists
----------------------
dataset.csv has 4,920 rows but only a few hundred distinct symptom
combinations: the same rows are repeated many times. With a random
train/test split almost every test row also appears in the training set, so
the model is tested on examples it has already memorised and scores ~100%.
That number says nothing about new patients.

This script:
  1. shows how much duplication there is and how much of the old test split
     leaked into training;
  2. removes duplicates and runs stratified k-fold cross-validation on the
     unique rows only, so no test row is ever seen during training;
  3. compares the Random Forest used by the app with a Decision Tree (the
     model the app used before) and a majority-class baseline;
  4. measures robustness when patients report only part of their symptoms;
  5. saves a confusion matrix and a JSON report in reports/.

Note: the dataset is synthetic (each disease has one fixed symptom list and
every row is that list with some symptoms removed), so even the honest
numbers describe this dataset, not real patients.

Usage (from the code/ folder):
    python evaluate.py
"""
import json
import os
import re
import sys
from collections import Counter

import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedKFold, train_test_split
from sklearn.preprocessing import LabelEncoder
from sklearn.tree import DecisionTreeClassifier

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app.services.ai_triage_service import SPECIALIST_MAP, build_model  # noqa: E402

SEED = 42
HERE = os.path.dirname(os.path.abspath(__file__))
DATASET = os.path.join(HERE, 'app', 'ai', 'data2', 'dataset.csv')
REPORT_DIR = os.path.join(HERE, 'reports')

# Fraction of each patient's symptoms that is hidden in the robustness test.
DROP_FRACTIONS = (0.0, 0.25, 0.5)
ROBUSTNESS_TRIALS = 5


def clean(symptom):
    return re.sub(r'\s+', '_', str(symptom).strip().lower())


def load_rows():
    """Return a list of (frozenset_of_symptoms, disease) for every CSV row."""
    df = pd.read_csv(DATASET)
    rows = []
    for _, row in df.iterrows():
        symptoms = frozenset(
            clean(v) for v in row.iloc[1:].dropna()
            if str(v).strip() and str(v).strip().lower() != 'nan'
        )
        rows.append((symptoms, str(row['Disease']).strip()))
    return rows


def to_matrix(symptom_sets, features):
    index = {s: i for i, s in enumerate(features)}
    X = np.zeros((len(symptom_sets), len(features)), dtype=np.int8)
    for r, symptoms in enumerate(symptom_sets):
        for s in symptoms:
            if s in index:
                X[r, index[s]] = 1
    return X


def make_models():
    return {
        'Majority baseline': DummyClassifier(strategy='most_frequent'),
        'Decision Tree': DecisionTreeClassifier(random_state=SEED),
        'Random Forest (app)': build_model(),
    }


def top_k_accuracy(model, X, y, k=3):
    if not hasattr(model, 'predict_proba'):
        return None
    proba = model.predict_proba(X)
    top = model.classes_[np.argsort(proba, axis=1)[:, -k:]]
    return float(np.mean([y[i] in top[i] for i in range(len(y))]))


def drop_symptoms(symptom_sets, fraction, rng):
    """Hide a fraction of each patient's symptoms (always keep at least one)."""
    out = []
    for symptoms in symptom_sets:
        symptoms = sorted(symptoms)
        keep = max(1, int(round(len(symptoms) * (1 - fraction))))
        out.append(frozenset(rng.choice(symptoms, size=keep, replace=False)))
    return out


def old_method(rows, features, le):
    """Reproduce the original evaluation: random split on all 4,920 rows."""
    sets = [s for s, _ in rows]
    X = to_matrix(sets, features)
    y = le.transform([d for _, d in rows])
    idx_train, idx_test = train_test_split(
        np.arange(len(rows)), test_size=0.2, random_state=SEED, stratify=y)
    train_keys = {rows[i] for i in idx_train}
    leaked = sum(rows[i] in train_keys for i in idx_test)
    model = DecisionTreeClassifier(random_state=SEED).fit(X[idx_train], y[idx_train])
    return {
        'testRows': int(len(idx_test)),
        'testRowsAlsoInTrain': int(leaked),
        'leakagePercent': round(100 * leaked / len(idx_test), 1),
        'decisionTreeAccuracy': round(100 * accuracy_score(y[idx_test], model.predict(X[idx_test])), 1),
    }


def main():
    rows = load_rows()
    unique = sorted(set(rows), key=lambda r: (r[1], sorted(r[0])))
    features = sorted({s for symptoms, _ in rows for s in symptoms})

    le = LabelEncoder().fit([d for _, d in rows])
    sets_u = [s for s, _ in unique]
    X_u = to_matrix(sets_u, features)
    y_u = le.transform([d for _, d in unique])

    # Same symptom set labelled with two different diseases?
    by_set = {}
    for s, d in unique:
        by_set.setdefault(s, set()).add(d)
    conflicting = sum(1 for ds in by_set.values() if len(ds) > 1)

    # Is every row just its disease's full symptom list with some symptoms
    # removed? If so the data is synthetic and very easy to separate.
    profiles = {}
    for s, d in unique:
        profiles.setdefault(d, set()).update(s)
    full_profile_rows = sum(1 for s, d in unique if s == profiles[d])
    nearest_ok = sum(
        1 for s, d in unique
        if max(profiles, key=lambda k: (len(s & profiles[k]) / len(s), -len(profiles[k]))) == d
    )

    per_class = Counter(y_u)
    n_splits = min(5, min(per_class.values()))

    print(f'Dataset: {len(rows)} rows, {len(le.classes_)} diseases, {len(features)} symptoms')
    print(f'Unique rows after removing duplicates: {len(unique)} '
          f'({100 * len(unique) / len(rows):.1f}% of the file)')
    print(f'Unique rows per disease: min {min(per_class.values())}, max {max(per_class.values())}')
    print(f'Symptom sets labelled with more than one disease: {conflicting}')
    print(f'Each disease has one fixed symptom list; {full_profile_rows} unique rows are that full list '
          f'and the rest are subsets of it.')
    print(f'"Closest symptom list" rule (no ML) labels {nearest_ok}/{len(unique)} unique rows correctly, '
          f'so this dataset is synthetic and easy to separate.\n')

    old = old_method(rows, features, le)
    print('--- Original method (random 80/20 split on all rows) ---')
    print(f"Test rows that also appear in training: {old['testRowsAlsoInTrain']}/{old['testRows']} "
          f"({old['leakagePercent']}%)")
    print(f"Decision Tree accuracy: {old['decisionTreeAccuracy']}%  <- inflated by leakage\n")

    to_specialist = np.vectorize(lambda c: SPECIALIST_MAP.get(le.classes_[c], 'General Practitioner'))

    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=SEED)
    rng = np.random.default_rng(SEED)
    results = {}
    APP = 'Random Forest (app)'
    CM_FRACTION = 0.5
    app_true, app_pred = [], []

    for name, _ in make_models().items():
        scores = {'accuracy': [], 'macroF1': [], 'top3': [], 'specialistAccuracy': []}
        robust = {f: [] for f in DROP_FRACTIONS}
        for train_idx, test_idx in skf.split(X_u, y_u):
            model = make_models()[name].fit(X_u[train_idx], y_u[train_idx])
            y_test = y_u[test_idx]
            pred = model.predict(X_u[test_idx])
            scores['accuracy'].append(accuracy_score(y_test, pred))
            scores['macroF1'].append(f1_score(y_test, pred, average='macro', zero_division=0))
            scores['top3'].append(top_k_accuracy(model, X_u[test_idx], y_test))
            scores['specialistAccuracy'].append(np.mean(to_specialist(y_test) == to_specialist(pred)))
            test_sets = [sets_u[i] for i in test_idx]
            for frac in DROP_FRACTIONS:
                trials = 1 if frac == 0 else ROBUSTNESS_TRIALS
                for _ in range(trials):
                    Xc = to_matrix(drop_symptoms(test_sets, frac, rng), features)
                    noisy_pred = model.predict(Xc)
                    robust[frac].append(accuracy_score(y_test, noisy_pred))
                    if name == APP and frac == CM_FRACTION:
                        app_true.extend(y_test)
                        app_pred.extend(noisy_pred)

        results[name] = {
            metric: {'mean': round(100 * float(np.mean(v)), 1), 'std': round(100 * float(np.std(v)), 1)}
            for metric, v in scores.items()
        }
        results[name]['robustness'] = {
            f'{int(f * 100)}%': round(100 * float(np.mean(v)), 1) for f, v in robust.items()
        }

    print(f'--- Honest evaluation: {n_splits}-fold stratified CV on {len(unique)} unique rows ---')
    header = f"{'Model':<22}{'Accuracy':>16}{'Macro F1':>16}{'Top-3':>10}{'Specialist':>12}"
    print(header)
    for name, r in results.items():
        acc = f"{r['accuracy']['mean']} +/- {r['accuracy']['std']}"
        f1 = f"{r['macroF1']['mean']} +/- {r['macroF1']['std']}"
        print(f"{name:<22}{acc:>16}{f1:>16}{r['top3']['mean']:>10}{r['specialistAccuracy']['mean']:>12}")

    print('\n--- Robustness: accuracy when part of each patient\'s symptoms is missing ---')
    print(f"{'Model':<22}" + ''.join(f'{f"{int(f * 100)}% hidden":>14}' for f in DROP_FRACTIONS))
    for name, r in results.items():
        print(f'{name:<22}' + ''.join(f'{v:>14}' for v in r['robustness'].values()))

    # Most frequent mistakes of the app model when half the symptoms are hidden
    cm = confusion_matrix(app_true, app_pred, labels=range(len(le.classes_)))
    off = [(cm[i, j], le.classes_[i], le.classes_[j])
           for i in range(len(cm)) for j in range(len(cm)) if i != j and cm[i, j]]
    off.sort(reverse=True)
    print(f'\n--- {APP}, {int(CM_FRACTION * 100)}% of symptoms hidden: most common mistakes (true -> predicted) ---')
    for count, true, pred in off[:10]:
        print(f'{count:>3}  {true} -> {pred}')

    os.makedirs(REPORT_DIR, exist_ok=True)
    report = {
        'dataset': {
            'rows': len(rows), 'uniqueRows': len(unique), 'diseases': len(le.classes_),
            'symptoms': len(features), 'conflictingSymptomSets': conflicting,
            'rowsEqualToFullDiseaseProfile': full_profile_rows,
            'closestProfileRuleCorrect': nearest_ok,
        },
        'originalMethod': old,
        'cvFolds': n_splits,
        'models': results,
        'appModelTopConfusionsHalfSymptomsHidden': [
            {'true': t, 'predicted': p, 'count': int(c)} for c, t, p in off[:10]
        ],
    }
    with open(os.path.join(REPORT_DIR, 'evaluation.json'), 'w', encoding='utf-8') as f:
        json.dump(report, f, indent=2)
    save_confusion_matrix(cm, le.classes_, f'{APP} with {int(CM_FRACTION * 100)}% of symptoms hidden '
                          f'(cross-validation, de-duplicated data)')
    print(f'\nReport saved to {os.path.relpath(REPORT_DIR, HERE)}/')


def save_confusion_matrix(cm, labels, title):
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        print('(matplotlib not installed: confusion matrix image skipped)')
        return
    fig, ax = plt.subplots(figsize=(14, 12))
    ax.imshow(cm, cmap='Blues')
    ax.set_xticks(range(len(labels)))
    ax.set_yticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=90, fontsize=7)
    ax.set_yticklabels(labels, fontsize=7)
    ax.set_xlabel('Predicted disease')
    ax.set_ylabel('True disease')
    ax.set_title(title)
    fig.tight_layout()
    fig.savefig(os.path.join(REPORT_DIR, 'confusion_matrix.png'), dpi=120)
    plt.close(fig)


if __name__ == '__main__':
    main()
