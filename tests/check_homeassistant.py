"""Optional parser check. Run python -m tests.check_homeassistant with PyYAML and Jinja2."""

import json

import jinja2
import yaml

from adamcontroller.homeassistant import home_assistant_yaml


class PackageLoader(yaml.SafeLoader):
    pass


def secret(loader, node):
    assert loader.construct_scalar(node) == "adam_controller_authorization"
    return "Bearer test-only"


PackageLoader.add_constructor("!secret", secret)


def check():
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
    for enabled in (False, True):
        package = yaml.load(home_assistant_yaml(8765, enabled), Loader=PackageLoader)
        (rest,) = package["rest"]
        assert rest["resource"] == "http://127.0.0.1:8765/v1/status"
        assert rest["headers"] == {"Authorization": "Bearer test-only"}
        rows = rest["sensor"] + rest["binary_sensor"]
        assert len(rows) == 8
        for row in rows:
            key = row["unique_id"].removeprefix("adam_controller_")
            available = env.from_string(row["availability"])
            render = env.from_string(row["value_template"])
            for data in (sample, dict(sample, mode="live", controls=False)):
                assert available.render(value_json=data) == "True"
                assert render.render(value_json=data) == str(data[key])
            for bad in (
                None,
                {},
                {"error": "no current readback"},
                dict(sample, connected=False),
                dict(sample, **{key: None}),
            ):
                assert available.render(value_json=bad) == "False"
            if key in ("left_db", "right_db"):
                other = "right_db" if key == "left_db" else "left_db"
                assert available.render(value_json=dict(sample, **{other: None})) == "True"
        commands = package.get("rest_command", {})
        assert len(commands) == (6 if enabled else 0)
        for spec in commands.values():
            assert spec["headers"] == rest["headers"]
            assert spec["url"] == "http://127.0.0.1:8765/v1/command"
            assert json.loads(spec["payload"])["action"] in ("mute", "dim", "step")
    print("Both packages parsed. Eight entity templates and six optional actions passed.")


if __name__ == "__main__":
    check()
