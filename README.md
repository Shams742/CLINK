# CLINK — Smart Outpatient Triage and Scheduling

CLINK is a final-year project exploring how machine learning can support outpatient symptom triage and appointment scheduling. It provides patient, doctor, and administrator workflows. A Random Forest model predicts a likely condition from the submitted symptoms and maps it to a specialist. Urgency is decided by explicit rules (red-flag symptoms and symptom severity), not by the model.

> **Research prototype:** CLINK is for academic demonstration only. It is not a medical device, does not provide a diagnosis, and must not be used for real clinical decisions or real patient data.

## Features

- Symptom submission and AI-assisted urgency classification
- Suggested specialist based on submitted symptoms
- Patient appointment booking and history
- Doctor case queue and appointment management
- Admin tools for user and schedule management
- Role-based access for patients, doctors, and administrators

## Screenshots

Taken from a local run with the sample data from `seed_data.py` (no real patients).

**Triage result with red flags.** Stroke signs are forced to URGENT and the patient is told to seek emergency care:

<img src="docs/screenshots/2_triage_result_red_flag.png" alt="Triage result showing an urgent case with stroke warning signs" width="720">

| Symptom submission | Appointment booking |
|---|---|
| <img src="docs/screenshots/1_submit_symptoms.png" alt="Symptom submission form" width="420"> | <img src="docs/screenshots/3_book_appointment.png" alt="Appointment booking with available time slots" width="420"> |
| **Doctor dashboard** (urgent cases first) | **Admin dashboard** |
| <img src="docs/screenshots/4_doctor_dashboard.png" alt="Doctor dashboard with assigned urgent cases" width="420"> | <img src="docs/screenshots/5_admin_dashboard.png" alt="Admin dashboard with patients and doctors" width="420"> |

## Technology

- Python 3.11+, Flask, SQLAlchemy, Flask-Login
- scikit-learn, NumPy, and pandas
- Jinja2, HTML, CSS, and JavaScript
- SQLite for local development; PostgreSQL/Supabase for deployment
- Vercel serverless entry point: api/index.py

## Run locally

### Requirements

- Python 3.11 or newer
- pip

### 1. Clone the repository and create a virtual environment

```bash
git clone https://github.com/Shams742/CLINK.git
cd CLINK
python -m venv .venv
```

Activate it on Windows PowerShell:

```powershell
./.venv/Scripts/Activate.ps1
```

Or on macOS/Linux:

```bash
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

### 2. Configure environment variables

Copy the example file:

```powershell
Copy-Item code/.env.example code/.env
```

Or on macOS/Linux:

```bash
cp code/.env.example code/.env
```

Edit code/.env and set a unique SECRET_KEY. For local development, leave DATABASE_URL unset to use the local SQLite database. Never put production credentials in this file or commit code/.env.

### 3. Create a local database and optional sample data

```bash
cd code
python create_db.py
python seed_data.py
```

Only seed a disposable local database. Do not run the seed script against production or any database containing real patient information. Demo credentials are intentionally not listed here; see seed_data.py for local-only sample account details.

### 4. Start the app

From the code directory:

```bash
python run.py
```

Then open http://localhost:5000.

## Tests

Install the test and evaluation tools (kept out of requirements.txt so the deployment stays small), then run from the code directory:

```bash
pip install pytest matplotlib
pytest tests/
python evaluate.py
```

## Deployment

The repository includes Vercel configuration. Set SECRET_KEY and DATABASE_URL in the hosting provider’s environment settings; never commit production values. Check the provider’s deployment settings before connecting or changing branches, since updates to the production branch may trigger a deployment.

## How triage works

1. **Condition prediction (ML).** The selected symptoms are encoded as a 131-symptom binary vector. A scikit-learn Random Forest (100 trees) predicts one of 41 conditions.
2. **Specialist.** The predicted condition is mapped to a specialist with a fixed table (`SPECIALIST_MAP` in `code/app/services/ai_triage_service.py`).
3. **Urgency (rules, not ML).** A case is **urgent** if:
   - any **red-flag** symptom is reported: weakness of one body side, slurred speech, altered sensorium (confusion), coma, breathlessness, chest pain, blood in sputum, stomach bleeding, acute liver failure; or
   - any symptom has a severity weight of 6 or more in `Symptom-severity.csv`.

   Red flags were added because the dataset's severity weights rate some danger signs low (for example stroke signs are weight 4), so the weight rule alone marked possible strokes and breathing difficulty as non-urgent. The result page lists the red flags found and tells the patient to seek emergency care.

## Model evaluation

Run `python evaluate.py` from the `code` folder. It writes `code/reports/evaluation.json` and `code/reports/confusion_matrix.png`.

### Why the earlier ~100% accuracy was wrong

`dataset.csv` has 4,920 rows but only **304 unique rows**: each symptom combination is repeated many times. With a random 80/20 split, **all 984 test rows also appeared in the training set**, so the model was tested on examples it had already seen. The 5-fold cross-validation had the same problem. Those numbers measured memorisation, not performance on new patients.

### Honest results

The duplicates are removed first, then 5-fold stratified cross-validation is run on the 304 unique rows, so no test row is ever seen in training.

| Model | Accuracy | Macro F1 | Specialist correct |
|---|---|---|---|
| Majority-class baseline | 3.3% | 0.2% | 13.8% |
| Decision Tree (previous model) | 62.1% ± 3.7 | 54.7% ± 3.5 | 72.0% |
| **Random Forest (current model)** | **100%** | **100%** | **100%** |

Robustness when patients report only part of their symptoms (random symptoms hidden from each test case):

| Model | 0% hidden | 25% hidden | 50% hidden |
|---|---|---|---|
| Decision Tree | 62.1% | 49.1% | 33.5% |
| **Random Forest** | **100%** | **98.2%** | **84.9%** |

The Random Forest was chosen because it is much more accurate and degrades far less when symptoms are missing. Its most common mistakes with half the symptoms hidden are between conditions that share symptoms (Hepatitis C/D/E, Dengue vs Malaria).

![Confusion matrix](code/reports/confusion_matrix.png)

### Limitation: the data is synthetic

These numbers describe this dataset, not real patients. Each disease in the dataset has one fixed list of symptoms, and every row is that list with some symptoms removed. A simple "closest symptom list" rule with no machine learning labels all 304 unique rows correctly. Real patients report symptoms in free text, have several conditions at once, and present differently, so real-world accuracy would be much lower. A clinical validation on real, consented patient data would be needed before any claim about clinical performance.

## Dataset

The model uses the Kaggle dataset **"Disease Symptom Prediction"** by Pranay Patil: <https://www.kaggle.com/datasets/itachi9604/disease-symptom-description-dataset>. The files in `code/app/ai/data2/` (`dataset.csv`, `Symptom-severity.csv`, `symptom_Description.csv`, `symptom_precaution.csv`) come from it. The dataset is licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The copies in this repository are unchanged and are shared under the same licence; if you reuse them, credit the original author and keep the same licence.

## Medical disclaimer

CLINK is a student research prototype. It does not diagnose, it has not been clinically validated, and it is not a medical device. Its predictions come from a small synthetic dataset and can be wrong. Do not use it to make decisions about anyone's health. Anyone with severe or sudden symptoms should contact emergency services.

## License and project paper

No open-source license is specified. Contact the project author before reusing or redistributing the code or included materials. The project paper, CLINK_Short_Paper.docx, is also included in this repository; review it to ensure it contains no information you want kept private.
