"""What someone new to the library, or an agent, meets first: results that print short, a message
that says what to change, and the free places in a rack."""

from ictdesign.cabling.cables import CableLine
from ictdesign.copper.poe import Port, Switch
from ictdesign.optical.budget import LossInput, PowerInput, calculate_loss, calculate_power
from ictdesign.pathways import conduit
from ictdesign.pathways.routing import Cable, route_cables
from ictdesign.power.poe import budget
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Device, Rack, device_type, free_positions, rack_report, rack_type


def test_large_results_print_as_a_line():
    loss = calculate_loss(LossInput(1310, length_km=6, connector_count=4, splice_count=2))
    assert str(loss).endswith("6 km: 4.6 dB of loss, 3 dB of margin to keep")
    power = calculate_power(PowerInput.from_loss("10gbase-lr", loss))
    assert str(power).endswith("works, allows 6.2 dB, 1.6 dB left at the receiver")
    ports = [Port(f"P{i}", pd_class=6, length_m=50) for i in range(8)]
    poe = str(budget(Switch("SW", budget_w=370, pse="Type 4", base_w=90), ports))
    assert poe.startswith("SW: 480 W of PoE for 8 ports, of 370 W, ") and poe.endswith("denied")
    fill = conduit.calculate("emt", 63, [CableLine.of("cat6a", 30)])
    assert ": 30 cables, " in str(fill) and "within the limits (40 % here)" in str(fill)
    layout = Layout(Floor("Hall", rect(0, 0, 9000, 6000), ceiling_mm=3600))
    for name, x_mm in (("A", 1000), ("B", 6000)):
        layout.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name=name), x_mm, 2000)
    layout.pathways.append(Pathway("Row", ((500, 2535), (8500, 2535)), 304.8,
                                   product="generic:ladder-12x4"))  # fmt: skip
    plan = route_cables(layout, [Cable("A-B", "A", "B", CableLine.of("cat6a", 24))])
    assert str(plan).startswith("1 cables routed over 1 segments; the fullest, pathway:Row:1, ")
    for result in (loss, power, fill, plan):
        assert len(str(result)) < 140


def test_a_tray_under_a_low_ceiling_is_told_the_height_that_fits():
    layout = Layout(Floor("Hall", rect(0, 0, 6000, 6000)))
    layout.pathways.append(Pathway("Tray", ((500, 3000), (5500, 3000)), 300))
    (p,) = layout.check()
    assert "lower it to 2595 mm" in p.message
    layout.pathways[0] = Pathway("Tray", ((500, 3000), (5500, 3000)), 300, 2595)
    assert layout.check() == []


def test_the_free_places_in_a_rack():
    rack = Rack(rack_type("generic-4-post-42u"))
    server, panel = device_type("server-2u"), device_type("patch-panel-24-1u")
    assert free_positions(rack, server) == [*range(1, 42)]
    rack.devices += [Device(server, 20), Device(panel, 41)]
    free = free_positions(rack, server)
    assert not {19, 20, 21, 40, 41} & set(free) and {18, 22, 39} <= set(free)
    report = rack_report(rack)
    assert (report.u_used, report.u_free) == (3, 39)
    assert str(report).startswith("3 of 42 units used, ") and str(report).endswith("0 problems")
    # Each place it gives is one the rack's own check accepts
    for u in free:
        rack.devices.append(Device(server, u))
        assert rack_report(rack).problems == ()
        rack.devices.pop()
    # A full-depth device needs the other face free too
    full = device_type("server-2u")
    assert full.is_full_depth
    assert free_positions(rack, full, face="rear") == free


def test_a_power_budget_with_no_link_prints_no_verdict():
    power = calculate_power(PowerInput.from_preset("10gbase-lr"))
    assert str(power).endswith(": allows 6.2 dB")
