from app.services.integration_bridge import ensure_ml_project_on_path, get_repo_model_status


def test_ensure_ml_project_on_path_exposes_root_src_modules():
    ensure_ml_project_on_path()

    import src
    from src.ml.model_loader import load_duration_regressor
    from src.validation.payments_validator import PaymentsValidator

    assert src is not None
    assert callable(load_duration_regressor)
    assert callable(PaymentsValidator)

    status = get_repo_model_status()
    assert set(status) >= {"processing_time", "anomaly_detection"}
    assert isinstance(status["processing_time"]["available"], bool)
    assert isinstance(status["anomaly_detection"]["available"], bool)
