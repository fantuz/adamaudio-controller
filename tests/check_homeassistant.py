"""Optional parser check. Run python -m tests.check_homeassistant with PyYAML and Jinja2."""

import json

import jinja2
import yaml

from adamcontroller.homeassistant import home_assistant_dashboard, home_assistant_yaml


class PackageLoader(yaml.SafeLoader):
    pass


def secret(loader, node):
    assert loader.construct_scalar(node) == loader.secret_key
    return "Bearer test-only"


PackageLoader.add_constructor("!secret", secret)


def check_dashboard(rest):
    dashboard = yaml.safe_load(home_assistant_dashboard())
    assert set(dashboard) == {"title", "views"}
    (view,) = dashboard["views"]
    assert set(view) == {"title", "path", "cards"}
    assert len(view["cards"]) == 2
    expected = {
        domain + "." + row["name"].lower().replace(" ", "_")
        for domain in ("sensor", "binary_sensor")
        for row in rest[domain]
    }
    for card in view["cards"]:
        assert set(card) == {"title", "type", "show_header_toggle", "entities"}
        assert card["type"] == "entities" and card["show_header_toggle"] is False
        for row in card["entities"]:
            assert set(row) == {"entity", "name"}
            expected.remove(row["entity"])
    assert not expected


def check(target=""):
    prefix = f"adam_studio_{target}" if target else "adam_controller"
    PackageLoader.secret_key = prefix + "_authorization"
    base = "https://127.0.0.1:8765/v1" + ("/studio/" + target if target else "")
    env = jinja2.Environment(undefined=jinja2.StrictUndefined, autoescape=False)
    sample = dict(
        mode="demo",
        model="A7V",
        connected=True,
        left_db=-9.0,
        right_db=-8.5,
        muted=False,
        dimmed=False,
        controls=True,
        age_ms=15,
    )
    if target:
        sample["target_id"] = target
    for enabled in (False, True):
        package = yaml.load(home_assistant_yaml(8765, enabled, target=target), Loader=PackageLoader)
        (rest,) = package["rest"]
        assert rest["resource"] == base + "/status"
        assert rest["headers"] == {"Authorization": "Bearer test-only"}
        if not target:
            check_dashboard(rest)
        rows = rest["sensor"] + rest["binary_sensor"]
        assert len(rest["sensor"]) == 6 and len(rest["binary_sensor"]) == 5
        templates = {
            row["unique_id"].removeprefix(prefix + "_"): (
                env.from_string(row["availability"]),
                env.from_string(row["value_template"]),
            )
            for row in rows
        }
        assert len(templates) == 11

        def expect(key, data, value):
            available, render = templates[key]
            assert available.render(value_json=data) == str(value is not None), (key, data)
            assert render.render(value_json=data) == str(value), (key, data, value)

        live = dict(sample, mode="live", controls=False)
        for key, (available, render) in templates.items():
            assert available.render() == "False" and render.render() == "None"
            for data in (sample, live):
                expected = dict(data, difference_db=0.5, pair_known=True, aging=False)
                expect(key, data, None if target and data is live else expected[key])
            for bad in (
                None,
                [],
                {},
                {"error": "no current readback"},
                dict(sample, connected=False),
                dict(sample, connected=1),
                dict(sample, mode="other"),
            ):
                expect(key, bad, None)
            if target:
                expect(key, dict(sample, target_id="0" * 32), None)
            for age in (None, -1, 7000, 8_000, True, 5.0, "15"):
                expect(key, dict(sample, age_ms=age), None)
        for age in (0, 4999, 5000, 6999):
            expect("aging", dict(sample, age_ms=age), age >= 5000)
        for key in ("muted", "dimmed", "controls"):
            for invalid in (None, "false", 0, 1):
                expect(key, dict(sample, **{key: invalid}), None)
        expect("controls", dict(live, controls=True), None)
        for model in (None, False, "", "   "):
            expect("model", dict(sample, model=model), None)
        for key in ("left_db", "right_db"):
            other = "right_db" if key == "left_db" else "left_db"
            for invalid in (None, False, "0", {}, [], -20.5, 6.5, 0.25, float("inf"), float("nan")):
                data = dict(sample, **{key: invalid})
                expect(key, data, None)
                expect(other, data, sample[other])
                expect("difference_db", data, None)
                expect("pair_known", data, False)
            missing = sample.copy()
            del missing[key]
            expect(key, missing, None)
            expect("pair_known", missing, False)
            expect("difference_db", missing, None)
        for left, right in ((0, 0), (-20, 6), (6, -20), (0.5, 0.0)):
            data = dict(sample, left_db=left, right_db=right)
            expect("pair_known", data, True)
            expect("difference_db", data, right - left)
        commands = package.get("rest_command", {})
        assert len(commands) == (6 if enabled else 0)
        for spec in commands.values():
            assert spec["headers"] == rest["headers"]
            assert spec["url"] == base + "/command"
            assert json.loads(spec["payload"])["action"] in ("mute", "dim", "step")
    scope = "Studio" if target else "Desktop and read-only dashboard"
    print(f"{scope} passed. Both packages, 11 entity templates and six optional actions checked.")


if __name__ == "__main__":
    check()
    check("1a" * 16)
