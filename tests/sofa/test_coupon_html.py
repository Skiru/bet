"""KUPON_<d>.html: the coupon's legs as a filterable page (bet.sofa.coupon_html).

The page holds exactly the legs of 11_coupon.json (a filter can hide a leg, the
file must not lose one), shows the start in Europe/Warsaw and names a start the
fixture check read differently. The PDF render writes it beside the PDF.
"""

from __future__ import annotations

import json
import random
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from bet.sofa import coupon_html as ch

ROOT = Path(__file__).parents[2]
CHROME = shutil.which("google-chrome") or shutil.which("chromium") or next(
    (p for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",)
     if Path(p).exists()), None)


def _leg(eid: int, match: str, ko: str, conf: float, **kw: Any) -> dict[str, Any]:
    return {
        "sofascore_event_id": eid, "group_key": f"sofa:{eid}", "match": match,
        "competition": "ITF X", "sport": "tennis", "kickoff_utc": ko,
        "market": "games_total", "subject": "", "line": 20.5,
        "direction": "OVER", "confidence": conf, "offered_odds": 1.20,
        "overround": 0.05, "sample_hit_rate": 0.9, "sample_observations": 10,
        "sample_size": 10, "position": kw.pop("position", 1), **kw,
    }


def _doc() -> dict[str, Any]:
    return {
        "created_at_utc": "2026-10-08T08:18:44Z", "positions": 3,
        "pdf_max_singles": None, "prints_builders": True,
        "singles": [
            _leg(1, "Early - Match", "2026-10-08T06:30:00Z", 0.90, locked=True,
                 position=None),
            _leg(2, "Noon - Match", "2026-10-08T09:30:00Z", 0.80, position=1),
            _leg(2, "Noon - Match", "2026-10-08T09:30:00Z", 0.75, position=2,
                 market="games_won_for", subject="a b",
                 reads=[{"verdict": "KEEP"}, {"verdict": "WATCH"}]),
            _leg(3, "Late - Match </script><b>", "2026-10-08T22:30:00Z", 0.72,
                 position=3, sport="football"),
        ],
        "builders": [], "legs": [],
    }


def test_the_page_holds_every_leg_with_local_times() -> None:
    doc = _doc()
    view = ch.build_view(doc, "2026-10-08", None)
    assert len(view["rows"]) == len(doc["singles"])
    assert [r["ko_local"] for r in view["rows"]] == [
        "2026-10-08 08:30", "2026-10-08 11:30", "2026-10-08 11:30",
        "2026-10-09 00:30"]
    # minutes since the day's local midnight: 00:30 the next day is past 1440
    assert [r["ko_min"] for r in view["rows"]] == [510, 690, 690, 1470]
    assert view["rows"][0]["locked"] and view["rows"][2]["verdict"] == "WATCH"
    assert view["rows"][1]["x"] == pytest.approx(0.96)


def test_a_start_the_fixture_check_read_differently_is_named() -> None:
    status = {"checked_at_utc": "2026-10-08T08:12:00Z", "events": {
        "1": {"start_utc": "2026-10-08T07:30:00Z",
              "checked_at_utc": "2026-10-08T08:12:00Z"},
        "2": {"start_utc": "2026-10-08T09:30:00Z",
              "checked_at_utc": "2026-10-08T08:12:00Z"}}}
    rows = ch.build_view(_doc(), "2026-10-08", status)["rows"]
    assert rows[0]["clock_note"] == "FIXTURE_CHECK: start 09:30"
    assert rows[1]["clock_note"] == ""  # same start: nothing to say
    assert rows[3]["clock_note"] == ""  # never checked
    assert rows[0]["clock_checked"] == "10:12"


def test_embedded_data_cannot_close_the_script_element() -> None:
    page = ch.render_html("2026-10-08", ch.build_view(_doc(), "2026-10-08", None))
    body = re.search(
        r'<script id="data" type="application/json">(.*?)</script>', page, re.S)
    assert body and "</" not in body.group(1)
    data = json.loads(body.group(1))
    assert any("</script>" in r["match"] for r in data["rows"])  # intact
    assert "__DATA__" not in page and "__DATE__" not in page


def test_write_html_lands_beside_the_pdf(tmp_path: Path) -> None:
    out = ch.write_html(tmp_path, _doc(), "2026-10-08")
    assert out == tmp_path / "KUPON_2026-10-08.html" and out.exists()
    assert not list(tmp_path.glob("*.tmp*"))


def test_pdf_render_and_rebuild_plan_carry_the_html() -> None:
    pdf = (ROOT / "scripts/sofa/build_coupon_pdf.py").read_text()
    assert "write_html(run, doc_json, args.date" in pdf
    plan = (ROOT / "src/bet/sofa/rebuild_plan.py").read_text()
    assert "KUPON_<d>.html" in plan


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome here")
def test_filters_work_in_a_browser(tmp_path: Path) -> None:
    assert CHROME
    page = ch.render_html("2026-10-08", ch.build_view(_doc(), "2026-10-08", None))
    probe = """
const set=(id,v)=>{const e=document.getElementById(id);
 if(e.type==="checkbox")e.checked=v;else e.value=v;e.dispatchEvent(new Event("input"))};
const n=()=>document.querySelectorAll("#body tr[data-id]").length;
const out={};const run=(k,f)=>{document.getElementById("reset").click();f();out[k]=n()};
run("all",()=>{});
run("window",()=>{set("t0","10:45");set("t1","13:00")});
run("cmin",()=>set("cmin","0.78"));
run("sport",()=>set("sport","football"));
run("nolock",()=>set("nolock",true));
run("q",()=>set("q","noon"));
run("odds",()=>{set("o0","1.3")});
run("xmin",()=>set("xmin","0.95"));
// operator 2026-10-31: no families' record on the page at all
out.nofam=!["famwrap","famplus","famnote","best"].some(id=>document.getElementById(id));
const pre=document.createElement("pre");pre.id="probe";
pre.textContent=JSON.stringify(out);document.body.appendChild(pre);
"""
    html = tmp_path / "probe.html"
    html.write_text(page.replace("</body>", f"<script>{probe}</script></body>"),
                    encoding="utf-8")
    dom = subprocess.run(
        [CHROME, "--headless=new", "--disable-gpu", "--virtual-time-budget=10000",
         "--dump-dom", html.as_uri()],
        capture_output=True, text=True, timeout=60, check=True).stdout
    m = re.search(r'<pre id="probe">(.*?)</pre>', dom, re.S)
    assert m, "the page's script did not run"
    assert json.loads(m.group(1)) == {
        "all": 4, "window": 2, "cmin": 2, "sport": 1, "nolock": 3, "q": 2,
        "odds": 0, "xmin": 2, "nofam": True}


# --- the filters, against an independent predicate, in a real browser --------

_SORTS = ("ko_local", "match", "confidence", "odds", "x", "margin", "line",
          "sample", "position")


def _expected(doc: dict[str, Any], day: str, f: dict[str, Any]) -> set[int]:
    """The ids (index in printed singles) a filter set must leave on the page,
    computed from the artifact alone - not through build_view."""
    from datetime import date, datetime, time
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("Europe/Warsaw")
    midnight = datetime.combine(date.fromisoformat(day), time(), tzinfo=tz)
    from bet.sofa import confidence as cf
    out: set[int] = set()
    for i, leg in enumerate(cf.printed_singles(doc)):
        ko = datetime.fromisoformat(
            leg["kickoff_utc"].replace("Z", "+00:00")).astimezone(tz)
        mins = int((ko - midnight).total_seconds() // 60)
        label = leg.get("display_market") or (
            f"{leg['market']}" + (f" ({leg['subject']})" if leg.get("subject")
                                  else ""))
        hay = f"{leg['match']} {leg.get('competition') or ''} {label} " \
              f"{leg.get('family') or leg['market']}".lower()
        odds = leg.get("offered_odds")
        ok = (
            ("t0" not in f or mins >= f["t0"])
            and ("t1" not in f or mins <= f["t1"])
            and ("cmin" not in f or leg["confidence"] >= f["cmin"])
            and ("o0" not in f or (odds is not None and odds >= f["o0"]))
            and ("o1" not in f or (odds is not None and odds <= f["o1"]))
            and ("sport" not in f or leg["sport"] == f["sport"])
            and ("comp" not in f or leg["competition"] == f["comp"])
            and ("fam" not in f or (leg.get("family") or leg["market"]) == f["fam"])
            and ("dir" not in f or leg["direction"] == f["dir"])
            and ("xmin" not in f or (_x(leg) is not None and _x(leg) >= f["xmin"]))
            and not (f.get("nolock") and leg.get("locked"))
            and not (f.get("readonly") and not leg.get("reads"))
            and ("q" not in f or f["q"].lower() in hay)
        )
        if ok:
            out.add(i)
    return out


def _x(leg: dict[str, Any]) -> float | None:
    """The page's x by hand: the artifact's own x, else confidence x odds."""
    if leg.get("x") is not None:
        return float(leg["x"])
    odds = leg.get("offered_odds")
    return None if odds is None else leg["confidence"] * odds


def _local_minutes(leg: dict[str, Any], day: str) -> int:
    from datetime import date, datetime, time
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("Europe/Warsaw")
    ko = datetime.fromisoformat(leg["kickoff_utc"].replace("Z", "+00:00"))
    midnight = datetime.combine(date.fromisoformat(day), time(), tzinfo=tz)
    return int((ko.astimezone(tz) - midnight).total_seconds() // 60)


def _random_filters(
    doc: dict[str, Any], day: str, rng: random.Random
) -> dict[str, Any]:
    """Random filter sets; half the bounds sit exactly on a leg's own value
    (a time, a confidence, a price), where an off-by-one in < vs <= shows."""
    singles = doc["singles"]
    pick = rng.choice(singles)
    other = rng.choice(singles)
    f: dict[str, Any] = {}
    if rng.random() < .5:
        lo, hi = sorted((_local_minutes(pick, day), _local_minutes(other, day)))
        if rng.random() < .5:
            f["t0"], f["t1"] = lo, hi
        else:
            f["t0" if rng.random() < .5 else "t1"] = lo
    if rng.random() < .3:
        f["t0"] = rng.randrange(0, 1400)  # alone, possibly after the day's legs
    if rng.random() < .5:
        f["cmin"] = (round(pick["confidence"], 2) if rng.random() < .5
                     else round(rng.uniform(0.6, 0.92), 2))
    if rng.random() < .4:
        a, z = sorted((pick["offered_odds"], other["offered_odds"]))
        if rng.random() < .5:
            f["o0"], f["o1"] = a, z
        else:
            f["o0" if rng.random() < .5 else "o1"] = a
    if rng.random() < .4:
        f["sport"] = pick["sport"]
    if rng.random() < .3:
        f["comp"] = pick["competition"]
    if rng.random() < .3:
        f["fam"] = pick.get("family") or pick["market"]
    if rng.random() < .3:
        f["dir"] = rng.choice(["OVER", "UNDER"])
    if rng.random() < .3:
        word = rng.choice(pick["match"].replace("'", " ").split())
        f["q"] = word[: rng.randrange(1, len(word) + 1)]
    if rng.random() < .15:
        f["q"] = rng.choice(pick["competition"].split())  # a competition word
    if rng.random() < .15:
        f["q"] = rng.choice(["zzzz", "(", "'", "&", "<b>", " "])
    if rng.random() < .3:
        x = _x(pick)
        f["xmin"] = x if rng.random() < .5 else round(rng.uniform(0.6, 1.4), 2)
    f["nolock"] = rng.random() < .3
    f["readonly"] = rng.random() < .2
    return f


def _hm(m: int) -> str:
    return f"{(m // 60) % 24:02d}:{m % 60:02d}"


def browser_sweep(
    doc: dict[str, Any], day: str, tmp_path: Path, n: int = 150, seed: int = 7,
    status: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Apply n random filter sets in headless Chrome and compare the ids left
    on the page with `_expected`; check every sort both ways (a match's legs
    follow the sort, matches follow their first leg). Returns {"checked": n,
    "failures": [...]}."""
    assert CHROME
    rng = random.Random(seed)
    cases = []
    for _ in range(n):
        f = _random_filters(doc, day, rng)
        # a time input can only hold HH:MM within the day
        ex = dict(f)
        for k in ("t0", "t1"):
            if k in f and f[k] >= 1440:
                del f[k], ex[k]
        cases.append({"f": {**f, **{k: _hm(f[k]) for k in ("t0", "t1") if k in f}},
                      "exp": sorted(_expected(doc, day, ex))})
    page = ch.render_html(day, ch.build_view(doc, day, status))
    probe = """
const cases=__CASES__, sorts=__SORTS__, out={cases:[],sorts:[],errs:[]};
window.onerror=e=>out.errs.push(String(e));
const G=id=>document.getElementById(id);
const set=(id,v)=>{const e=G(id);if(e.type==="checkbox")e.checked=!!v;else e.value=v;
  e.dispatchEvent(new Event("input"))};
const ids=()=>[...document.querySelectorAll("#body tr[data-id]")].map(t=>+t.dataset.id);
const IDS=["t0","t1","cmin","xmin","o0","o1","sport","comp","fam","dir","q"];
for(const c of cases){
  G("reset").click();
  for(const k of IDS)if(k in c.f)set(k,String(c.f[k]));
  set("nolock",c.f.nolock);set("readonly",c.f.readonly);
  const got=ids().sort((a,b)=>a-b);
  const empty=!!document.querySelector("#body tbody.empty");
  out.cases.push({got,empty,count:G("count").textContent});
}
G("reset").click();
for(const k of sorts){
  for(let pass=0;pass<2;pass++){
    // each sort opens in its natural direction, then the other way
    const d=(k==="confidence"||k==="x"||k==="odds")?-1:1;setSort(k,pass?-d:d);
    const rows=[...document.querySelectorAll("#body tr[data-id]")]
      .map(t=>+t.dataset.id);
    // text keys: the matches' first legs monotone under the browser's own
    // collation (what the eye reads as alphabetical), numbers in Python
    const f=[];rows.forEach((i,j)=>{if(!j||R[i].event!==R[rows[j-1]].event)f.push(R[i][k])});
    let mono=true;
    for(let i=1;i<f.length;i++){const c=String(f[i-1]).localeCompare(String(f[i]));
      if(sortDir>0?c>0:c<0)mono=false}
    out.sorts.push({k,pass,rows,mono,desc:sortDir<0});
  }
}
const pre=document.createElement("pre");pre.id="probe";
pre.textContent=JSON.stringify(out);document.body.appendChild(pre);
""".replace("__CASES__", json.dumps(cases)).replace(
        "__SORTS__", json.dumps(list(_SORTS)))
    html = tmp_path / "sweep.html"
    html.write_text(page.replace("</body>", f"<script>{probe}</script></body>"),
                    encoding="utf-8")
    dom = subprocess.run(
        [CHROME, "--headless=new", "--disable-gpu", "--virtual-time-budget=120000",
         "--dump-dom", html.as_uri()],
        capture_output=True, text=True, timeout=300, check=True).stdout
    m = re.search(r'<pre id="probe">(.*?)</pre>', dom, re.S)
    assert m, "the page's script did not run"
    import html as htmllib
    out = json.loads(htmllib.unescape(m.group(1)))
    failures: list[str] = list(out["errs"])
    for c, r in zip(cases, out["cases"]):
        if r["got"] != c["exp"]:
            failures.append(f"filters {c['f']} group={c['group']}: page "
                            f"{len(r['got'])} legs, expected {len(c['exp'])}")
        if not c["exp"] and not r["empty"]:
            failures.append(f"filters {c['f']}: no 'nothing matches' row")
        if len(r["got"]) != len(set(r["got"])):
            failures.append(f"filters {c['f']}: a leg shown twice")
    view = ch.build_view(doc, day, status)["rows"]
    for srt in out["sorts"]:
        k, desc = srt["k"], srt["desc"]
        tag = f"sort {k} pass {srt['pass']}"
        if sorted(srt["rows"]) != list(range(len(view))):
            failures.append(f"{tag}: legs lost or doubled")
        evs = [view[i]["event"] for i in srt["rows"]]
        # one block per match: a match's legs are drawn together
        blocks = [e for j, e in enumerate(evs) if j == 0 or e != evs[j - 1]]
        if len(blocks) != len(set(blocks)):
            failures.append(f"{tag}: a match split")
        if k in ("ko_local", "match"):
            if not srt["mono"]:
                failures.append(f"{tag}: matches not ordered")
            continue
        key = {"line": "line_num", "sample": "sample_rate"}.get(k, k)
        vals = [view[i][key] for i in srt["rows"]]
        firsts = [v for j, v in enumerate(vals) if j == 0 or evs[j] != evs[j - 1]]
        known = [v for v in firsts if v is not None]
        # a match follows its first leg; unknowns go last
        if known != sorted(known, reverse=desc) or firsts[: len(known)] != known:
            failures.append(f"{tag}: matches not ordered")
        for j in range(1, len(vals)):
            a, b = vals[j - 1], vals[j]
            if evs[j] != evs[j - 1]:
                continue
            if a is None and b is not None:
                failures.append(f"{tag}: an unknown before a known leg")
                break
            if a is not None and b is not None and (b > a if desc else b < a):
                failures.append(f"{tag}: legs not ordered")
                break
    return {"checked": len(cases), "failures": failures}


def _synthetic(n: int = 90, seed: int = 3) -> dict[str, Any]:
    rng = random.Random(seed)
    singles = []
    for i in range(n):
        eid = 100 + i // 3
        hh, mm = divmod(rng.randrange(6 * 4, 24 * 4 + 6) * 15, 60)
        day = "2026-10-08" if hh < 24 else "2026-10-09"
        ko = f"{day}T{hh % 24:02d}:{mm:02d}:00Z"
        odds = rng.choice([1.1, 1.2, 1.3, 1.5, 2.0])
        singles.append(_leg(
            eid, f"Team {eid} - Rival {eid} (K)'s", ko,
            rng.choice([0.7, 0.75, 0.8, 0.85, 0.9, 0.93]),
            position=None if i % 5 == 0 else i,
            locked=i % 5 == 0, offered_odds=odds,
            sport=rng.choice(["tennis", "football", "hockey"]),
            market=rng.choice(["games_total", "goals_total", "winner"]),
            subject=rng.choice(["", "a b"]), line=rng.choice([7.5, 10.5, 20.5, 2.5]),
            direction=rng.choice(["OVER", "UNDER"]),
            competition=rng.choice(["ITF A", "Liga B", "NHL"]),
            sample_hit_rate=rng.choice([0.9, 0.8, 0.95]),
            sample_observations=rng.choice([10, 20])))
        if i % 4 == 1:  # read; the reason carries markup that must stay text
            singles[-1]["reads"] = [{"verdict": "KEEP", "author": "analyst",
                                     "reason": f"<b>form</b> & 'h2h' {i}"}]
        if i % 7 == 0:  # an artifact's own rounded x, off confidence x odds
            leg = singles[-1]
            leg["x"] = round(leg["confidence"] * leg["offered_odds"], 4) + (
                0.0001 if i % 2 else -0.0001)
    return {"created_at_utc": "2026-10-08T08:18:44Z", "positions": n,
            "pdf_max_singles": None, "prints_builders": True,
            "singles": singles, "builders": [], "legs": []}


def test_the_page_has_no_family_record_filter_tag_or_button() -> None:
    """Operator 2026-10-31: the families' record ("rodzina na plusie") is
    gone - no filter, no tag, no "x ≥ 1 i rodzina na plusie" button; the
    "min. x" filter stays."""
    view = ch.build_view(_synthetic(), "2026-10-08")
    assert "families" not in view["meta"]
    assert all("fam_plus" not in r and "fam_note" not in r for r in view["rows"])
    page = ch.render_html("2026-10-08", view)
    for gone in ('id="famplus"', 'id="famwrap"', 'id="famnote"', 'id="best"',
                 "na plusie", "family_record"):
        assert gone not in page, gone
    assert 'id="xmin"' in page


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome here")
def test_random_filter_sets_and_every_sort_match_an_independent_predicate(
    tmp_path: Path,
) -> None:
    result = browser_sweep(_synthetic(), "2026-10-08", tmp_path, n=120)
    assert result["checked"] == 120
    assert not result["failures"], result["failures"][:5]


def test_the_peer_note_is_the_pdfs_own_sentence() -> None:
    from bet.sofa.peer_choice import label

    doc = _doc()
    doc["singles"][1]["peer"] = {
        "preferred": True, "peers": 1, "band": [1.04, 1.16]}
    rows = ch.build_view(doc, "2026-10-08", None)["rows"]
    assert rows[1]["starred"] and rows[1]["peer"] == label(doc["singles"][1])
    assert "najpewniejsza z 2 nóg tego meczu w pasie kursu 1.04" in rows[1]["peer"]
    assert rows[2]["peer"] == "" and not rows[2]["starred"]


# --- the analysts' notes ---------------------------------------------------------


def _read_doc() -> dict[str, Any]:
    doc = _doc()
    doc["singles"][2]["reads"] = [
        {"verdict": "KEEP", "author": "analyst", "reason": "Form holds <i>x</i>."},
        {"verdict": "WATCH", "author": "verifier", "reason": "Rest & travel."}]
    bleg = {k: doc["singles"][2][k] for k in ("market", "subject", "line",
                                               "direction", "confidence")}
    doc["builders"] = [{
        "sofascore_event_id": 2, "match": "Noon - Match", "competition": "ITF X",
        "kickoff_utc": "2026-10-08T09:30:00Z", "combined_probability": 0.6,
        "best_for_fixture": True, "ev_after_haircut": 0.1,
        "legs": [{**bleg, "odds": 1.2},
                 {**bleg, "market": "games_total", "subject": "", "odds": 1.3}]}]
    return doc


def test_a_read_legs_notes_ride_on_its_row_and_its_builder_leg() -> None:
    view = ch.build_view(_read_doc(), "2026-10-08", None)
    rows = view["rows"]
    assert rows[2]["read_done"] and [n["author"] for n in rows[2]["notes"]] == [
        "analyst", "verifier"]
    assert rows[2]["notes"][0]["reason"] == "Form holds <i>x</i>."
    assert not rows[1]["read_done"] and rows[1]["notes"] == []
    # a builder's leg carries no reads itself: it shows the single's read of
    # the same leg, and none where no single of that leg was read
    legs = view["builders"][0]["legs"]
    assert legs[0]["notes"] == rows[2]["notes"] and legs[1]["notes"] == []


def test_read_notes_skip_a_leg_without_a_graders_key() -> None:
    doc = _read_doc()
    doc["legs"] = [{"reads": [{"verdict": "KEEP"}]}]  # no event, no market
    doc["builders"][0]["legs"].append({"odds": 1.1})  # a builder leg too
    legs = ch.build_view(doc, "2026-10-08", None)["builders"][0]["legs"]
    assert legs[-1]["notes"] == []


def test_a_match_whose_read_legs_were_all_removed_is_not_unread() -> None:
    doc = _doc()
    removed = _leg(3, "Late - Match", "2026-10-08T22:30:00Z", 0.8,
                   sport="football", reads=[{"verdict": "WATCH",
                                             "author": "analyst", "reason": "r"}])
    doc["removed_by_reads"] = [removed]
    events = ch.build_view(doc, "2026-10-08", None)["meta"]["read_events"]
    assert "sofa:3" in events and "sofa:2" in events and "sofa:1" not in events


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome here")
def test_the_page_shows_each_read_and_calls_no_match_unread(tmp_path: Path) -> None:
    """Reads are on request (2026-11-02): an unread match or builder leg is
    no warning any more - the page shows the reads that exist."""
    page = ch.render_html("2026-10-08", ch.build_view(_read_doc(), "2026-10-08",
                                                      None))
    probe = """
const set=(id,v)=>{const e=document.getElementById(id);e.checked=v;
 e.dispatchEvent(new Event("input"))};
const out={};
out.notes=[...document.querySelectorAll("#body tr[data-id] details.rn")].map(d=>d.textContent);
out.markup=document.querySelectorAll("#body tr[data-id] details.rn i").length;
const q0=s=>document.querySelector(s).textContent;
out.unread=(q0("header")+q0(".tw")+q0(".tool")).includes("nieczytan");
out.kept=document.querySelectorAll("#body tr[data-id] .tag.ok").length;
// the builder sits in its own match's block
out.blev=[...document.querySelectorAll("#body .bl")].map(b=>b.closest("tbody").dataset.ev);
out.blnotes=document.querySelectorAll("#body .bl details.rn").length;
out.blunread=[...document.querySelectorAll("#body .bl .tag.warn")].length;
out.readchip=!!document.querySelector('#chips .chip[data-t="readonly"]');
set("readonly",true);
out.readonly=document.querySelectorAll("#body tr[data-id]").length;
const pre=document.createElement("pre");pre.id="probe";
pre.textContent=JSON.stringify(out);document.body.appendChild(pre);
"""
    html = tmp_path / "probe.html"
    html.write_text(page.replace("</body>", f"<script>{probe}</script></body>"),
                    encoding="utf-8")
    dom = subprocess.run(
        [CHROME, "--headless=new", "--disable-gpu", "--virtual-time-budget=10000",
         "--dump-dom", html.as_uri()],
        capture_output=True, text=True, timeout=60, check=True).stdout
    m = re.search(r'<pre id="probe">(.*?)</pre>', dom, re.S)
    assert m, "the page's script did not run"
    import html as htmllib
    out = json.loads(htmllib.unescape(m.group(1)))
    assert len(out["notes"]) == 1
    note = out["notes"][0]
    assert "KEEP (analityk)" in note and "WATCH (weryfikator)" in note
    assert "Form holds <i>x</i>." in note and "Rest & travel." in note
    assert out["markup"] == 0  # the reason is text, never markup
    # the leg's WATCH is the bad tag, not "przeczytana"
    assert out["kept"] == 0
    assert not out["unread"]
    assert out["blev"] == ["2"] and out["blnotes"] == 1 and out["blunread"] == 0
    assert out["readchip"] and out["readonly"] == 1


def _probe(page: str, probe: str, tmp_path: Path, phone: bool = False) -> Any:
    """Run `probe` in the page in headless Chrome (a profile kept in tmp_path)
    and return what it passes to done(). `phone`: the page sits in a 390 px
    frame (an iPhone 13 Pro) - headless Chrome keeps a window >= 500 px."""
    assert CHROME
    done = ('const done=o=>{const t=JSON.stringify(o);if(parent!==window)'
            'parent.postMessage(t,"*");else{const p=document.createElement("pre");'
            'p.id="probe";p.textContent=t;document.body.appendChild(p)}};')
    html = tmp_path / "probe.html"
    html.write_text(page.replace("</body>", f"<script>{done}{probe}</script></body>"),
                    encoding="utf-8")
    url = html.as_uri()
    if phone:
        host = tmp_path / "host.html"
        host.write_text(
            '<body><script>addEventListener("message",e=>{const p=document.'
            'createElement("pre");p.id="probe";p.textContent=e.data;document.body.'
            'appendChild(p)})</script><iframe src="probe.html" style="border:0;'
            'width:390px;height:844px"></iframe></body>', encoding="utf-8")
        url = host.as_uri()
    dom = subprocess.run(
        [CHROME, "--headless=new", "--disable-gpu", "--window-size=1280,900",
         f"--user-data-dir={tmp_path / 'prof'}", "--virtual-time-budget=10000",
         "--dump-dom", url],
        capture_output=True, text=True, timeout=60, check=True).stdout
    m = re.search(r'<pre id="probe">(.*?)</pre>', dom, re.S)
    assert m, "the page's script did not run"
    import html as htmllib
    return json.loads(htmllib.unescape(m.group(1)))


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome here")
def test_a_long_day_draws_in_chunks_and_loses_no_leg(tmp_path: Path) -> None:
    # 450 legs: the page draws 200, the rest follows on "pokaż więcej"
    page = ch.render_html("2026-10-08", ch.build_view(_synthetic(450), "2026-10-08"))
    out = _probe(page, """
const G=id=>document.getElementById(id);
const n=()=>document.querySelectorAll("#body tr[data-id]").length;
const out={first:n(),more:!!G("more")};
for(let i=0;i<10&&G("more");i++)G("more").click();
out.all=n();out.left=!!G("more");
out.ids=new Set([...document.querySelectorAll("#body tr[data-id]")]
 .map(t=>t.dataset.id)).size;
done(out);
""", tmp_path)
    assert out["first"] <= 200 + 3 and out["more"]  # whole matches per chunk
    assert out["all"] == 450 and out["ids"] == 450 and not out["left"]


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome here")
def test_chips_upcoming_and_saved_filters(tmp_path: Path) -> None:
    doc = _synthetic()
    page = ch.render_html("2026-10-08", ch.build_view(doc, "2026-10-08"))
    sports = {s["sport"] for s in doc["singles"]}
    out = _probe(page, """
const G=id=>document.getElementById(id);
const n=()=>document.querySelectorAll("#body tr[data-id]").length;
const out={all:n(),chips:{}};
document.querySelectorAll("#chips .chip[data-sport]").forEach(c=>{
  if(!c.dataset.sport)return;
  c.click();out.chips[c.dataset.sport]=[n(),G("sport").value,c.classList.contains("on")]});
G("reset").click();
// every start of 2026-10-08 is in the past: "nierozpoczęte" leaves nothing
document.querySelector('#chips .chip[data-t="upcoming"]').click();
out.upcoming=n();out.badge=G("fcount").textContent;
G("reset").click();
document.querySelector('#chips .chip[data-t="xone"]').click();
out.xmin=G("xmin").value;
out.saved=JSON.parse(localStorage.getItem("kupon:2026-10-08")).xmin;
out.page_w=document.documentElement.scrollWidth;out.view_w=window.innerWidth;
done(out);
""", tmp_path, phone=True)
    assert out["all"] == 90
    assert set(out["chips"]) == sports
    for sport, (n, chosen, on) in out["chips"].items():
        assert n == sum(s["sport"] == sport for s in doc["singles"])
        assert chosen == sport and on
    assert out["upcoming"] == 0 and out["badge"] == "1"
    assert out["xmin"] == "1.00" and out["saved"] == "1.00"
    assert out["page_w"] <= out["view_w"]


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome here")
def test_saved_filters_are_restored_on_reopen(tmp_path: Path) -> None:
    page = ch.render_html("2026-10-08", ch.build_view(_synthetic(), "2026-10-08"))
    first = _probe(page, """
const G=id=>document.getElementById(id);G("sport").value="hockey";
G("sport").dispatchEvent(new Event("input"));
done(document.querySelectorAll("#body tr[data-id]").length);
""", tmp_path)
    # the same profile opens the page again: the filter is back
    again = _probe(page, """
done([document.getElementById("sport").value,
 document.querySelectorAll("#body tr[data-id]").length]);
""", tmp_path)
    assert again == ["hockey", first] and first < 90


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome here")
def test_review_fixes_hold_on_a_phone(tmp_path: Path) -> None:
    page = ch.render_html("2026-10-08", ch.build_view(_synthetic(450), "2026-10-08"))
    out = _probe(page, """
const G=id=>document.getElementById(id);
const n=()=>document.querySelectorAll("#body tr[data-id]").length;
const out={};
// coming back to the page keeps the drawn chunks and an open note
G("foldall").click();G("more").click();out.before=n();
const d=document.querySelector("#body details.rn");d.open=true;
document.dispatchEvent(new Event("visibilitychange"));
out.after=n();out.open=d.isConnected&&d.open;
// a header click shows in the sort list
document.querySelector('th[data-k="line"]').click();
const so=G("sort");out.sort=so.options[so.selectedIndex].textContent;
// a match's card header shows its start time
const ko=document.querySelector("#body tr.m .when");
out.ko=getComputedStyle(ko).display!=="none"&&ko.textContent.length===5;
out.badge=G("fcount").textContent;
// an open panel is not stuck over the legs
G("ftoggle").click();out.pos=getComputedStyle(G("tool")).position;
out.page_w=document.documentElement.scrollWidth;out.view_w=window.innerWidth;
done(out);
""", tmp_path, phone=True)
    assert out["after"] == out["before"] > 200 and out["open"]
    assert out["sort"] == "linia ↑"
    assert out["ko"] and out["badge"] == ""
    assert out["pos"] == "static"
    assert out["view_w"] == 390 and out["page_w"] <= 390


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome here")
def test_a_saved_family_filter_from_the_old_page_filters_nothing(
        tmp_path: Path) -> None:
    doc = _synthetic()
    page = ch.render_html("2026-10-08", ch.build_view(doc, "2026-10-08"))
    # a state the old page saved (operator 2026-10-31 removed the box)
    _probe(page, """
localStorage.setItem("kupon:2026-10-08",JSON.stringify({famplus:true}));done(0);
""", tmp_path)
    out = _probe(page, """
done(document.querySelectorAll("#body tr[data-id]").length);
""", tmp_path)
    assert out == 90


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome here")
def test_phone_panel_comma_decimals_and_a_next_days_date(tmp_path: Path) -> None:
    doc = _synthetic()
    page = ch.render_html("2026-10-08", ch.build_view(doc, "2026-10-08"))
    out = _probe(page, """
const G=id=>document.getElementById(id);
const n=()=>document.querySelectorAll("#body tr[data-id]").length;
const out={};
// the panel's checkboxes stay boxes beside their words (not stretched to the row)
G("ftoggle").click();out.box=G("nolock").getBoundingClientRect().width;
// a Polish keyboard types a comma: the filter reads it as the dot
G("cmin").value="0,8";G("cmin").dispatchEvent(new Event("input"));out.comma=n();
G("reset").click();
// a match header: a start on the next day carries its date
// (the header reads the match's first leg in the artifact)
out.next=[...document.querySelectorAll("#body tbody.mg")].filter(t=>
  V.rows.find(r=>r.event_id===t.dataset.ev).ko_local.slice(0,10)!=="2026-10-08")
  .map(t=>t.querySelector("tr.m .when").textContent);
done(out);
""", tmp_path, phone=True)
    assert out["box"] <= 24
    assert out["comma"] == sum(s["confidence"] >= 0.8 for s in doc["singles"])
    assert out["next"] and all(t.endswith("(10-09)") for t in out["next"])


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome here")
def test_an_open_page_moves_its_clock_without_a_redraw(tmp_path: Path) -> None:
    import datetime as dt
    start = dt.datetime.now(dt.UTC).replace(microsecond=0) + dt.timedelta(minutes=30)
    day = f"{start:%Y-%m-%d}"
    doc = _doc()
    doc["singles"] = [_leg(7, "Soon - Match", f"{start:%Y-%m-%dT%H:%M:%SZ}", 0.8)]
    page = ch.render_html(day, ch.build_view(doc, day))
    out = _probe(page, """
const tag=()=>document.querySelector("#body .clk").textContent;
const before=tag(),row=document.querySelector("#body tr[data-id]");
const real=Date.now;Date.now=()=>real()+40*60000;paint();
done([before,tag(),row.isConnected]);
""", tmp_path)
    assert re.fullmatch(r"za (29|30) min", out[0])
    assert out[1] == "rozpoczęty" and out[2]


def _contrast(fg: str, bg: str) -> float:
    def lum(h: str) -> float:
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    a, b = sorted((lum(fg), lum(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def test_print_keeps_the_table_and_small_labels_are_readable() -> None:
    css = ch._TEMPLATE
    # an A4 page is narrower than 760 px: the cards are the screen's only
    assert "@media screen and (max-width:760px){" in css
    assert "@media print,(min-width:761px){" in css
    assert "@media (max-width:760px)" not in css
    # the 11 px card labels (--dim) on a card (--s1) and on the page (--bg)
    tok = dict(re.findall(r"--(dim|s1|bg):(#[0-9a-f]{6})", css.split("@media")[0]))
    assert _contrast(tok["dim"], tok["s1"]) >= 4.5
    assert _contrast(tok["dim"], tok["bg"]) >= 4.5


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome here")
def test_a_phone_names_the_match_being_read_and_says_a_repeated_reason_once(
        tmp_path: Path) -> None:
    doc = _synthetic(150)
    for leg in doc["singles"]:  # one reason for every leg of a match
        leg["reads"] = [{"verdict": "KEEP", "author": "analyst",
                         "reason": f"match {leg['sofascore_event_id']} <i>ok</i>"}]
    page = ch.render_html("2026-10-08", ch.build_view(doc, "2026-10-08"))
    out = _probe(page, """
const G=id=>document.getElementById(id),c=G("cur");
// headless --dump-dom runs no animation frames: the scroll handler's work by hand
const wait=async()=>cur();
(async()=>{try{const out={top:c.hidden};
G("foldall").click();
const hs=G("body").getElementsByClassName("m"),h=hs[2];
// the third match's header scrolled under the tool row, its legs in view
const y=h.getBoundingClientRect().bottom+scrollY-G("tool").offsetHeight+5;
window.scrollTo(0,y);await wait();
out.shown=!c.hidden;out.name=c.textContent.includes(h.querySelector(".mt").textContent);
c.click();await wait();
out.tapped=Math.abs(h.getBoundingClientRect().top-G("tool").getBoundingClientRect().bottom)<=2;
// a folded match has nothing under the bar: no name
window.scrollTo(0,y);await wait();h.click();window.scrollTo(0,h.getBoundingClientRect().bottom+scrollY-G("tool").offsetHeight+5);
await wait();out.folded_hidden=c.hidden;h.click();
// the panel open: no bar; Escape closes the panel
G("ftoggle").click();out.open_hidden=getComputedStyle(c).display==="none";
document.body.focus();
document.dispatchEvent(new KeyboardEvent("keydown",{key:"Escape",bubbles:true}));
out.esc_closed=!G("tool").classList.contains("open");
// the reason: in full on a match's first leg, "the same" on the next ones
const first=hs[0].nextElementSibling,second=first.nextElementSibling;
out.first=first.querySelector("details.rn summary").textContent;
out.second=second.querySelector("details.rn summary").textContent;
out.second_full=second.querySelector("details.rn>div").textContent;
done(out)}catch(e){done({err:String(e)})}})();
""", tmp_path, phone=True)
    assert out["top"] and out["shown"] and out["name"] and out["tapped"]
    assert out["folded_hidden"]
    assert out["open_hidden"] and out["esc_closed"]
    assert "<i>ok</i>" in out["first"]
    assert out["second"].endswith("to samo uzasadnienie co przy nodze wyżej")
    assert "<i>ok</i>" in out["second_full"]


def test_pdf_and_page_share_one_leg_x() -> None:
    """Review 2026-10-31: build_coupon_pdf kept its own copy of leg_x. The
    PDF imports bet.sofa.coupon_html.leg_x, so both paths give the same x."""
    from scripts.sofa import build_coupon_pdf as pdf

    assert pdf.leg_x is ch.leg_x
    sport = {"x": 0.9123, "confidence": 0.8, "offered_odds": 1.2}
    single = {"confidence": 0.75, "offered_odds": 1.31}
    for leg in (sport, single):
        x = ch.leg_x(leg)
        assert x is not None
        assert pdf._x_cell(leg) == f"{x:.2f}"
    assert ch.leg_x(sport) == 0.9123
    assert ch.leg_x(single) == pytest.approx(0.75 * 1.31)
    assert ch.leg_x({"confidence": 0.7}) is None
    assert pdf._x_cell({"confidence": 0.7}) == "—"


# --- one page: every match one collapsible block ------------------------------


def _stat_row(eid: int, match: str, ko: str, conf: float | None, **kw: Any
              ) -> dict[str, Any]:
    """A row as bet.sofa.stat_section_view.build writes it."""
    return {"key": f"{eid}|corners_total||9.5|OVER", "event_id": str(eid),
            "match": match, "competition": "Liga S", "ko_utc": ko,
            "family": "corners", "market_key": "corners_total", "line": 9.5,
            "direction": "OVER", "market": "Liczba rzutów rożnych: powyżej 9.5",
            "odds": 1.9, "p": 0.6, "gap": 0.074, "implied": 0.5263,
            "odds_now": 1.9, "still": True, "first_seen_utc": ko,
            "confidence": conf, "reason": "", "matchup": "zestawienie 7/10",
            "referee": "", "h2h": "h2h corners_total: 11, 8", "style": "",
            "notes": [], **kw}


def _section_page() -> str:
    doc = _read_doc()  # a builder on match 2
    stat = {"caption": "Przewagi nad ceną nie ma.", "rule": "r", "frozen": False,
            "rows": [
                _stat_row(3, "Late - Match", "2026-10-08T22:30:00Z", 0.6),
                _stat_row(9, "Only - Section", "2026-10-08T15:00:00Z", None,
                          key="9|cards_points_total||4.5|UNDER", family="cards",
                          market_key="cards_points_total", direction="UNDER",
                          still=False, market="Kartki: poniżej 4.5")]}
    return ch.render_html("2026-10-08", ch.build_view(doc, "2026-10-08"), None, stat)


def test_the_stat_rows_carry_the_pages_clock() -> None:
    page = _section_page()
    stat = json.loads(re.search(
        r'<script id="stat" type="application/json">(.*?)</script>', page,
        re.S).group(1))  # type: ignore[union-attr]
    assert [(r["ko_local"], r["ko_min"]) for r in stat["rows"]] == [
        ("2026-10-09 00:30", 1470), ("2026-10-08 17:00", 1020)]
    assert "tabS" not in page and "paneA" not in page and 'id="builders"' not in page
    assert 'id="group"' not in page


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome here")
def test_matches_fold_hold_their_section_and_builder_and_remember(
        tmp_path: Path) -> None:
    page = _section_page()
    out = _probe(page, """
const G=id=>document.getElementById(id),q=s=>document.querySelector(s);
const tb=k=>q('#body tbody.mg[data-ev="'+k+'"]');
const evs=()=>[...document.querySelectorAll("#body tbody.mg")].map(t=>t.dataset.ev).sort();
const set=(id,v)=>{const e=G(id);if(e.type==="checkbox")e.checked=v;else e.value=v;
 e.dispatchEvent(new Event("input"))};
const out={};
// a fresh page: every match folded, the header still says what is inside
out.blocks=evs();
out.closed=document.querySelectorAll("#body tbody.mg.closed").length;
out.fold=G("foldall").textContent;
out.head3=tb("3").querySelector("tr.m").textContent;
out.sec3=[...tb("3").querySelectorAll("tr.sec")].length;
out.ssh3=!!tb("3").querySelector("tr.ssh");
out.legs9=tb("9").querySelectorAll("tr[data-id]").length;
out.sec9=tb("9").querySelector("tr.sec").textContent;
out.bl2=!!tb("2").querySelector(".bl")&&!q("#body tbody.mg:not([data-ev='2']) .bl");
out.secvis0=getComputedStyle(tb("3").querySelector("tr.sec")).display;
// a header's button unfolds its match
tb("3").querySelector(".tg").click();
out.aria=tb("3").querySelector(".tg").getAttribute("aria-expanded");
out.secvis1=getComputedStyle(tb("3").querySelector("tr.sec")).display;
out.fold1=G("foldall").textContent;
G("foldall").click();out.allopen=document.querySelectorAll("#body tbody.mg.closed").length;
out.fold2=G("foldall").textContent;
G("foldall").click();out.allclosed=document.querySelectorAll("#body tbody.mg.closed").length;
tb("3").querySelector("tr.m").click();
// "pokaż" and the section chip
set("show","kupon");out.kupon=[evs(),document.querySelectorAll("#body tr.sec").length];
set("show","sekcja");out.sekcja=[evs(),document.querySelectorAll("#body tr[data-id]").length];
G("reset").click();
q('#chips .chip[data-t="seconly"]').click();
out.seconly=[evs(),tb("3").querySelectorAll("tr[data-id]").length];
G("reset").click();
// a missing confidence fails a set minimum; the section's own market
set("cmin","0.55");out.cmin=[evs(),document.querySelectorAll("#body tr.sec").length];
G("reset").click();
out.famopt=[...G("fam").options].some(o=>o.value==="cards_points_total");
set("fam","cards_points_total");out.fam=evs();
G("reset").click();set("dir","UNDER");out.dir=document.querySelectorAll("#body tr.sec").length;
G("reset").click();set("t0","16:00");set("t1","18:00");out.window=evs();
G("reset").click();
out.count=G("count").textContent;
// a search unfolds what it finds, the stored state stays
set("q","early");out.search=[evs(),tb("1").classList.contains("closed")];
G("reset").click();
out.after=[tb("1").classList.contains("closed"),tb("3").classList.contains("closed")];
const q0=s=>document.querySelector(s).textContent;
out.unread=(q0("header")+q0(".tw")+q0(".tool")).includes("nieczytan");
done(out);
""", tmp_path)
    assert out["blocks"] == ["1", "2", "3", "9"]
    assert out["closed"] == 4 and out["fold"] == "Rozwiń wszystkie"
    assert "Late - Match" in out["head3"]
    assert "1 noga kuponu" in out["head3"] and "1 w sekcji" in out["head3"]
    assert "pewność do 0.720" in out["head3"]
    assert out["sec3"] == 1 and out["ssh3"]
    assert out["legs9"] == 0 and "wypadła" in out["sec9"]
    assert out["bl2"]
    assert out["secvis0"] == "none"
    assert out["aria"] == "true" and out["secvis1"] != "none"
    assert out["fold1"] == "Rozwiń wszystkie"
    assert out["allopen"] == 0 and out["fold2"] == "Zwiń wszystkie"
    assert out["allclosed"] == 4
    assert out["kupon"] == [["1", "2", "3"], 0]
    assert out["sekcja"] == [["3", "9"], 0]
    assert out["seconly"] == [["3", "9"], 1]
    assert out["cmin"] == [["1", "2", "3"], 1]
    assert out["famopt"] and out["fam"] == ["9"]
    assert out["dir"] == 1
    assert out["window"] == ["9"]
    assert "4 mecze" in out["count"] and "2 z 2 nóg sekcji" in out["count"]
    assert out["search"] == [["1"], False]
    assert out["after"] == [True, False]
    assert not out["unread"]
    # the same browser opens the page again: match 3 is still unfolded
    again = _probe(page, """
done([...document.querySelectorAll("#body tbody.mg")].map(t=>
  t.dataset.ev+":"+(t.classList.contains("closed")?"c":"o")).sort());
""", tmp_path)
    assert again == ["1:c", "2:c", "3:o", "9:c"]


@pytest.mark.skipif(CHROME is None, reason="no headless Chrome here")
def test_print_unfolds_and_draws_every_match(tmp_path: Path) -> None:
    page = ch.render_html("2026-10-08", ch.build_view(_synthetic(450), "2026-10-08"))
    out = _probe(page, """
dispatchEvent(new Event("beforeprint"));
const rows=[...document.querySelectorAll("#body tr[data-id]")];
done({n:rows.length,more:!!document.getElementById("more"),
 closed:document.querySelectorAll("#body tbody.mg.closed").length,
 css:[...document.styleSheets[0].cssRules].some(r=>r.media&&r.media.mediaText==="screen"&&
  r.cssRules[0].selectorText.includes(".mg.closed"))});
""", tmp_path)
    # every match drawn; a folded one is folded on the screen only
    assert out["n"] == 450 and not out["more"] and out["closed"] > 0 and out["css"]
