# BankFlow-AI Validation and ML

A focused project scaffold for BankFlow-AI data validation, master-data validation, rule-based anomaly detection, machine-learning experiments, and tests. It does not include backend services, APIs, database integration, file-processing workers, or frontend code. No validation rules or models are implemented yet.

## Folders

- `data/sample/`: small sample files to be added later.
- `data/processed/`: generated or transformed data; contents are excluded from version control.
- `data/reference/`: reference data used by future master-data validation.
- `src/validation/`: validation modules, including `master_data/`, `anomaly_detection/`, and `ml/`.
- `src/validation/ml/models/`: location for generated model artifacts; artifacts are excluded from version control.
- `notebooks/`: future Jupyter experiments.
- `tests/`: future pytest coverage organized by component.
- `docs/`: notes for validation rules, reference data, and ML experiments.

## Windows setup

From this directory, create and activate a virtual environment in PowerShell:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

For Command Prompt, activate with `.venv\Scripts\activate.bat` instead. To leave the environment, run `deactivate`.
