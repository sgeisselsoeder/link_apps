import pytest

from common.schemas import AssetDefinition
from siproms.core.models import MODELS
from siproms.core.service import AssetService
from sisit.core.service import PlantService


@pytest.mark.parametrize("asset_type", ["motor_drive", "pump"])
def test_operating_point_matches_dynamic_simulation(asset_type):
    m = MODELS[asset_type]()
    op = m.operating_point()
    res = m.simulate(3000, dt=0.01, samples=10)  # > 7 thermische Zeitkonstanten
    assert res["summary"]["final"]["speed_rpm"] == pytest.approx(op["speed_rpm"], rel=1e-3)
    assert res["summary"]["final"]["temp_c"] == pytest.approx(op["temp_c"], abs=0.2)


def test_tank_steady_state_level():
    m = MODELS["tank"]()
    res = m.simulate(20000, dt=0.5, samples=10)
    assert res["summary"]["final"]["level_m"] == pytest.approx(m.operating_point()["level_m"], rel=1e-2)


def test_overload_violates_temperature_limit():
    m = MODELS["motor_drive"]()
    assert m.simulate(1200, {"load": 1.5})["summary"]["limit_exceeded"]
    assert not m.simulate(1200, {"load": 1.0})["summary"]["limit_exceeded"]


def test_invalid_params_and_inputs():
    from common.schemas import ServiceError
    svc = AssetService(seed_demo=False)
    with pytest.raises(ServiceError):
        svc.create_asset("motor_drive", params={"voltage_v": -5})
    a = svc.create_asset("tank")
    with pytest.raises(ServiceError):
        svc.simulate(a["asset_id"], 10, {"load": 1.0})  # Tank kennt keinen Eingang 'load'


@pytest.mark.parametrize("asset_type", ["motor_drive", "pump", "tank"])
def test_exported_assets_are_importable_in_sisit(asset_type):
    """Formatkompatibilität: jedes SIPROMS-Asset lässt sich in SISIT einbinden und simulieren."""
    svc = AssetService(seed_demo=False)
    a = svc.create_asset(asset_type)
    exported = svc.export_asset(a["asset_id"])
    as_json = AssetDefinition.model_validate_json(exported.model_dump_json())
    plant = PlantService()
    plant.import_asset(as_json, "imported_1", connect_from="buffer_1", connect_to="sink_1")
    plant.step(1800)
    comp = next(c for c in plant.state().components if c.id == "imported_1")
    assert comp.processed > 0
