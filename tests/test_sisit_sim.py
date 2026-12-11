import pytest

from common.schemas import AssetDefinition, PlantInterface, ServiceError, ThermalModel
from sisit.core.service import PlantService


def test_basic_line_reaches_source_rate():
    svc = PlantService()
    svc.step(3 * 3600)
    st = svc.state()
    # Quelle liefert 6/min = 360/h, Engpass machine_2 (9 s) schafft 400/h
    assert 340 <= st.throughput_per_h <= 360
    assert st.energy_kwh > 0


def test_stopped_machine_blocks_flow():
    svc = PlantService()
    svc.command("machine_1", "stop")
    svc.step(1800)
    assert svc.state().produced == 0


def test_fault_and_clear():
    svc = PlantService()
    svc.inject_fault("machine_2", "test")
    assert next(c for c in svc.state().components if c.id == "machine_2").state == "fault"
    svc.clear_fault("machine_2")
    with pytest.raises(ServiceError) as e:
        svc.clear_fault("machine_2")
    assert e.value.code == "conflict"


@pytest.mark.parametrize("cid,param,value,code", [
    ("ghost_1", "speed_m_s", 1, "not_found"),
    ("conveyor_1", "speed_m_s", 99, "invalid"),
    ("conveyor_1", "colour", 1, "invalid"),
    ("conveyor_1", "speed_m_s", "fast", "invalid"),
])
def test_param_validation(cid, param, value, code):
    with pytest.raises(ServiceError) as e:
        PlantService().set_param(cid, param, value)
    assert e.value.code == code


def _asset(rise=48.0, max_temp=120.0):
    return AssetDefinition(asset_id="m_1", name="Testantrieb", asset_type="motor_drive", parameters={},
                           plant_interface=PlantInterface(role="machine", cycle_time_s=8, power_kw=13.8,
                                                          thermal=ThermalModel(tau_s=400, temp_rise_k_at_nominal=rise,
                                                                               max_temp_c=max_temp)))


def test_asset_machine_overheats_under_overload():
    svc = PlantService()
    svc.remove_component("machine_1")
    # direkt auf die Senke, damit die Presse nicht durch den Engpass machine_2 blockiert (= abkühlt)
    svc.import_asset(_asset(), "press_1", connect_from="conveyor_1", connect_to="sink_1")
    svc.set_param("source_1", "rate_per_min", 20)
    svc.set_param("press_1", "load", 1.6)  # 48 K * 1.6² = 123 K Übertemperatur > 95 K Reserve
    svc.step(3600)
    press = next(c for c in svc.state().components if c.id == "press_1")
    assert press.state == "fault" and press.fault == "overtemperature"


def test_asset_machine_stays_cool_at_nominal_load():
    svc = PlantService()
    svc.remove_component("machine_1")
    svc.import_asset(_asset(), "press_1", connect_from="conveyor_1", connect_to="sink_1")
    svc.set_param("source_1", "rate_per_min", 20)
    svc.step(3600)
    press = next(c for c in svc.state().components if c.id == "press_1")
    assert press.state == "running" and press.temperature_c < 120


def test_emergency_stop_stops_everything():
    svc = PlantService()
    svc.start()
    res = svc.emergency_stop("test")
    assert not svc.running
    assert all(c.state == "stopped" for c in svc.state().components)
    assert len(res["stopped"]) == 7
