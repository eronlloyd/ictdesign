"""Load GPU cluster builds into a live NetBox and read them back.

    NETBOX_URL=http://localhost:8000 NETBOX_TOKEN=... \\
        python scripts/netbox_roundtrip.py [slug ...] [--sus N]

For each generation of ``data/superpods.toml`` (all of them by default), builds it with
``network.netbox.superpod_build``, creates every object through NetBox's REST API on a site of
its own (device types and the rest are shared, and made only once), then reads the site back
and compares devices by type, interfaces, transceiver modules by type, cables by fabric and
type, every cable's two ends and each part's id (``netbox.with_ids``) with
``network.netbox.counts``. Exits 1 on any difference. Uses the standard library only.

The slug ``ipam-campus`` instead loads a two-site address plan (``network.ipam``): its VLAN
groups, VLANs, prefixes and gateway addresses, compared with ``network.ipam.netbox.counts``.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections import Counter

from ictdesign.netbox import with_ids
from ictdesign.network import ipam
from ictdesign.network.ipam import netbox as ipam_netbox
from ictdesign.network.netbox import counts, superpod_build, to_netbox
from ictdesign.network.rail import superpods

IPAM = "ipam-campus"  # the address plan's round trip, beside the generations

URL = os.environ.get("NETBOX_URL", "http://localhost:8000").rstrip("/")
TOKEN = os.environ.get("NETBOX_TOKEN", "")


def call(method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    scheme = "Bearer" if TOKEN.startswith("nbt_") else "Token"
    req = urllib.request.Request(f"{URL}/api/{path}", data=data, method=method, headers={
        "Authorization": f"{scheme} {TOKEN}", "Content-Type": "application/json",
        "Accept": "application/json"})  # fmt: skip
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            text = r.read()
            return json.loads(text) if text else None
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{method} {path}: {e.code} {e.read()[:2000]!r}") from None


def every(path: str) -> list[dict]:
    out, offset = [], 0
    sep = "&" if "?" in path else "?"
    while True:
        page = call("GET", f"{path}{sep}limit=1000&offset={offset}")
        out += page["results"]
        offset += 1000
        if offset >= page["count"]:
            return out


def create(path: str, rows: list[dict], chunk: int = 500) -> list[dict]:
    made = []
    for i in range(0, len(rows), chunk):
        made += call("POST", path, rows[i : i + chunk])
    return made


def missing(path: str, rows: list[dict], key: str, query=lambda r: "") -> list[dict]:
    """The rows not yet in NetBox, found by ``key``."""
    have = {r[key] for r in every(path + query(rows))}
    return [r for r in rows if r[key] not in have]


def load(data: dict) -> None:
    create("extras/custom-fields/",
           missing("extras/custom-fields/", data["custom_fields"], "name"))  # fmt: skip
    makers = missing("dcim/manufacturers/", data["manufacturers"], "slug")
    create("dcim/manufacturers/", makers)
    create("dcim/device-roles/", missing("dcim/device-roles/", data["device_roles"], "slug"))
    new_types = missing("dcim/device-types/", data["device_types"], "slug")
    create("dcim/device-types/", [{**t, "manufacturer": {"slug": t["manufacturer"]}}
                                  for t in new_types])  # fmt: skip
    fresh = {t["slug"] for t in new_types}
    create("dcim/interface-templates/", [{**r, "device_type": {"slug": r["device_type"]}}
                                         for r in data["interface_templates"]
                                         if r["device_type"] in fresh])  # fmt: skip
    create("dcim/module-bay-templates/", [{**r, "device_type": {"slug": r["device_type"]}}
                                          for r in data["module_bay_templates"]
                                          if r["device_type"] in fresh])  # fmt: skip
    have = {m["model"] for m in every("dcim/module-types/")}
    new = [r["model"] for r in data["module_types"] if r["model"] not in have]
    create("dcim/module-types/", [{"manufacturer": {"slug": "generic"}, "model": m} for m in new])
    site = create("dcim/sites/", data["sites"])[0]
    racks = {r["name"]: r["id"] for r in create(
        "dcim/racks/", [{**r, "site": site["id"]} for r in data["racks"]])}  # fmt: skip
    types = {t["slug"]: t["id"] for t in every("dcim/device-types/")}
    roles = {r["slug"]: r["id"] for r in every("dcim/device-roles/")}
    devices = {d["name"]: d["id"] for d in create("dcim/devices/", [
        {"name": d["name"], "device_type": types[d["device_type"]], "role": roles[d["role"]],
         "site": site["id"], **({"rack": racks[d["rack"]]} if "rack" in d else {}),
         **{k: d[k] for k in ("position", "face", "custom_fields") if k in d}}
        for d in data["devices"]])}  # fmt: skip
    bays = {(b["device"]["name"], b["name"]): b["id"]
            for b in every(f"dcim/module-bays/?site_id={site['id']}")}  # fmt: skip
    modtypes = {m["model"]: m["id"] for m in every("dcim/module-types/")}
    create("dcim/modules/", [{"device": devices[m["device"]],
                              "module_bay": bays[(m["device"], m["module_bay"])],
                              "module_type": modtypes[m["module_type"]]}
                             for m in data["modules"]])  # fmt: skip
    ifaces = {(i["device"]["name"], i["name"]): i["id"]
              for i in every(f"dcim/interfaces/?site_id={site['id']}")}  # fmt: skip

    def ends(terms):
        return [{"object_type": t["object_type"], "object_id": ifaces[(t["device"], t["name"])]}
                for t in terms]  # fmt: skip

    create("dcim/cables/", [{**c, "a_terminations": ends(c["a_terminations"]),
                             "b_terminations": ends(c["b_terminations"])}
                            for c in data["cables"]], chunk=250)  # fmt: skip


def read(site: str) -> dict:
    s = call("GET", f"dcim/sites/?slug={site}")["results"][0]["id"]
    devices = every(f"dcim/devices/?site_id={s}")
    modules = every(f"dcim/modules/?site_id={s}")
    cables = every(f"dcim/cables/?site_id={s}")
    racks = every(f"dcim/racks/?site_id={s}")
    n_ifaces = call("GET", f"dcim/interfaces/?site_id={s}&limit=1")["count"]

    def end(terms):
        t = terms[0]["object"]
        return f"{t['device']['name']}:{t['name']}"

    return {
        "devices": dict(Counter(d["device_type"]["slug"] for d in devices)),
        "interfaces": n_ifaces,
        "modules": dict(Counter(m["module_type"]["model"] for m in modules)),
        "cables": dict(Counter(c["label"].split("-")[0] for c in cables)),
        "cable_types": dict(Counter(c.get("type") or "" for c in cables)),
        "positions": {d["name"]: (float(d["position"]), d["face"]["value"]) for d in devices
                      if d.get("position") is not None},
        "lengths": {c["label"]: float(c["length"]) for c in cables
                    if c.get("length") is not None},
        "ends": {c["label"]: (end(c["a_terminations"]), end(c["b_terminations"]))
                 for c in cables},
        "part_ids": part_ids([*racks, *devices, *cables]),
    }  # fmt: skip


def part_ids(objects: list[dict]) -> list[str]:
    return sorted(x["custom_fields"]["part_id"] for x in objects)


def ipam_plan() -> ipam.SitePlan:
    """A two-site campus plan: IPv4 subnets per VLAN, links and a VLAN ID used at both sites."""
    return ipam.allocate_sites("10.250.0.0/16", {
        "IPAM campus HQ": [ipam.Need("Staff", hosts=400, vlan=10),
                           ipam.Need("Voice", hosts=200, vlan=20),
                           ipam.Need("Uplink", hosts=2, reserved=0, growth_pct=0)],
        "IPAM campus annex": [ipam.Need("Staff", hosts=60, vlan=10),
                              ipam.Need("Cameras", hosts=20, vlan=30)],
    })  # fmt: skip


def load_ipam(data: dict) -> None:
    sites = {s["slug"]: s["id"] for s in create("dcim/sites/", data["sites"])}

    def scoped(row: dict) -> dict:
        if "scope" not in row:
            return row
        out = {k: v for k, v in row.items() if k != "scope"}
        return {**out, "scope_id": sites[row["scope"]]}

    groups = {g["slug"]: g["id"] for g in create(
        "ipam/vlan-groups/", [scoped(g) for g in data["vlan_groups"]])}  # fmt: skip
    vlans = {(v["group"], v["vid"]): made["id"] for v, made in zip(data["vlans"], create(
        "ipam/vlans/", [{**v, "group": groups[v["group"]]} for v in data["vlans"]]),
        strict=True)}  # fmt: skip
    rows = []
    for p in data["prefixes"]:
        row = scoped(p)
        if "vlan" in p:
            row["vlan"] = vlans[(p["vlan"]["group"], p["vlan"]["vid"])]
        rows.append(row)
    create("ipam/prefixes/", rows)
    create("ipam/ip-addresses/", data["ip_addresses"])


def read_ipam(data: dict) -> dict:
    parent = data["prefixes"][0]["prefix"]
    groups = {g["slug"] for g in data["vlan_groups"]}
    group_of = {g["id"]: g["slug"] for g in every("ipam/vlan-groups/") if g["slug"] in groups}
    vlans = [v for v in every("ipam/vlans/") if v["group"] and v["group"]["id"] in group_of]
    by_id = {v["id"]: (group_of[v["group"]["id"]], v["vid"]) for v in vlans}
    prefixes = every(f"ipam/prefixes/?within_include={parent}")
    addresses = every(f"ipam/ip-addresses/?parent={parent}")
    return {
        "prefixes": sorted(
            (
                p["prefix"],
                p["status"]["value"],
                (p.get("scope") or {}).get("slug", ""),
                by_id[p["vlan"]["id"]] if p.get("vlan") else None,
            )
            for p in prefixes
        ),  # fmt: skip
        "vlans": sorted((by_id[v["id"]][0], v["vid"], v["name"]) for v in vlans),
        "ip_addresses": sorted((a["address"], a["description"]) for a in addresses),
    }


def ipam_round_trip() -> int:
    t0 = time.time()
    data = ipam_netbox.to_netbox(ipam_plan())
    if call("GET", f"dcim/sites/?slug={data['sites'][0]['slug']}")["count"]:
        print(f"{IPAM}: site {data['sites'][0]['slug']} exists; skipped", flush=True)
        return 0
    load_ipam(data)
    want, got = ipam_netbox.counts(data), read_ipam(data)
    diff = [k for k in want if want[k] != got[k]]
    print(
        f"{IPAM}: {len(want['prefixes'])} prefixes, {len(want['vlans'])} VLANs, "
        f"{len(want['ip_addresses'])} addresses in {time.time() - t0:.0f} s: "
        f"{'differs in ' + ', '.join(diff) if diff else 'same'}",
        flush=True,
    )
    for k in diff:
        print(f"  {k}: want {want[k]}, got {got[k]}")
    return 1 if diff else 0


def main(argv: list[str]) -> int:
    sus = 1
    if "--sus" in argv:
        i = argv.index("--sus")
        sus = int(argv[i + 1])
        argv = argv[:i] + argv[i + 2 :]
    slugs = argv or [*superpods(), IPAM]
    failed = 0
    for slug in slugs:
        if slug == IPAM:
            failed += ipam_round_trip()
            continue
        t0 = time.time()
        data = with_ids(to_netbox(superpod_build(slug, sus), site=f"{slug} {sus} SU"))
        site = data["sites"][0]["slug"]
        if call("GET", f"dcim/sites/?slug={site}")["count"]:
            print(f"{slug}: site {site} exists; skipped", flush=True)
            continue
        load(data)
        want, got = counts(data), read(site)
        want["part_ids"] = part_ids([*data["racks"], *data["devices"], *data["cables"]])
        diff = [k for k in want if want[k] != got[k]]
        c = want
        print(
            f"{slug}: {sum(c['devices'].values())} devices, {c['interfaces']} interfaces, "
            f"{sum(c['modules'].values())} modules, {len(c['ends'])} cables in "
            f"{time.time() - t0:.0f} s: {'differs in ' + ', '.join(diff) if diff else 'same'}",
            flush=True,
        )
        for k in diff:
            if k == "ends":
                bad = [x for x in want[k] if want[k][x] != got[k].get(x)][:5]
                print("  ends:", [(x, want[k][x], got[k].get(x)) for x in bad])
            else:
                print(f"  {k}: want {want[k]}, got {got[k]}")
        failed += bool(diff)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
