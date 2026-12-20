# Home Assistant on the same computer

**Upgrading to v3.1.0** — Export a new package with HTTPS URLs. Configure trust for the controller issuer in your Home Assistant environment before sending the token. The automatic issuer changes on desktop restart. For unattended use, see [persistent automation identities](HTTPS.md#upgrading-automation-clients). Leave certificate verification enabled.

ADAM Controller exports a [Home Assistant configuration package](https://www.home-assistant.io/docs/configuration/packages/) for a single desktop instance and a separate read-only dashboard. The default package reads status. An optional version adds six actions for simulated monitors. No custom Home Assistant component is needed.

**Check where Home Assistant runs first.** The controller listens only on `127.0.0.1`. The Home Assistant process and the desktop controller must share that loopback interface. A separate machine, a virtual machine or a container with its own network namespace cannot reach it. Opening the Home Assistant dashboard in a browser on the controller computer does not change where requests originate.

## Start with read-only status

1. Launch ADAM Controller in **Demo**. Open **Tools → Local automation…**. Check the HTTPS port (default `8765`), leave **Allow Demo commands** off and choose **Start**.
2. Select **Export Home Assistant…** and save the package as `adam_controller.yaml` beside Home Assistant’s `configuration.yaml`. The package contains only a reference to the authorization secret. If the HTTPS port changes, export the file again. Both desktop exports require a new filename. Review replacement files before updating your existing configuration.
3. Choose **Copy token**. In Home Assistant’s [secrets.yaml](https://www.home-assistant.io/docs/configuration/secrets/) add the following entry. Replace `<token>` including the brackets with the controller token. Keep the word `Bearer` and one space before the token, as required by the [REST sensor authorization header](https://www.home-assistant.io/integrations/sensor.rest/#accessing-an-http-authentication-protected-endpoint).

   ```yaml
   adam_controller_authorization: "Bearer <token>"
   ```

4. Merge this entry into `configuration.yaml`. If the `homeassistant` or `packages` key already exists, use that section. Include this package only once. If you already load a folder with `!include_dir_named`, you can put the exported file there instead.

   ```yaml
   homeassistant:
     packages:
       adam_controller: !include adam_controller.yaml
   ```

5. [Check the configuration](https://www.home-assistant.io/docs/configuration/#validating-the-configuration), then restart Home Assistant. Look for **ADAM Controller mode** and **ADAM Controller model**. With the default simulated pair selected, expect `demo` and `A7V`. Step down once in the desktop app and wait for the next poll. Both available trims should move down by 0.5 dB.

The default token lasts for one server session. Stopping the server or changing pairs ends that session. Start the service again, update `secrets.yaml` with the new token, and reload the affected Home Assistant integrations or restart Home Assistant. To reuse a token, supply `ADAM_CONTROLLER_TOKEN` to the desktop process before launch. Use 48 randomly generated lowercase hexadecimal characters without the `Bearer` prefix in that environment variable. The secret in Home Assistant still needs the prefix.

Keep tokens private. The [`!secret` directive](https://www.home-assistant.io/docs/configuration/secrets/) separates the header from the package. The secret file itself is plain text. Keep it out of version control and shared diagnostics.

## Add the desktop dashboard

1. With the local service running, choose **Export dashboard…**. Save `adam_dashboard.yaml` beside `configuration.yaml`, outside any folder loaded as packages. This file defines a dashboard with **Stereo** and **Session** cards. It contains no token, service calls or controls, even if the package includes Demo actions.
2. Compare the dashboard’s entity IDs with the ones in Home Assistant. The file assumes the default names, such as `sensor.adam_controller_left_trim`. Adjust any renamed entities or numbered duplicates. Keep your existing dashboards intact.
3. Merge this entry into the `lovelace` section of `configuration.yaml`. Use the filename you actually saved.

   ```yaml
   lovelace:
     dashboards:
       adam-monitors:
         mode: yaml
         title: ADAM Controller
         show_in_sidebar: true
         filename: adam_dashboard.yaml
   ```

4. Check the configuration and restart Home Assistant. Open **ADAM Controller**. With the default simulated pair, expect **Both trims known** on and **Trim difference** at +0.5 dB. A linked step should preserve that difference.

## What the dashboard shows

One [RESTful integration](https://www.home-assistant.io/integrations/rest/) request reads `GET /v1/status` every five seconds with a three-second timeout. All eleven entities share the response. The dashboard reads their states without requesting another poll.

| ADAM Controller entity | Meaning |
| --- | --- |
| Mode and model | The active session (`demo` or `live`) and reported model. |
| Left trim and right trim | Ext trim in dB. An absent side, unknown value or non-Ext channel has no trim reading. Each side is checked independently. |
| Trim difference | Right minus left in dB. Positive means higher right trim. Unavailable unless both readings are valid. |
| Both trims known | On when both values are valid half-dB steps between −20 and +6 dB inclusive. Off for a missing or invalid side. |
| Sample age | Age in milliseconds when the server returned the status. This is a snapshot, independent of audio delay. |
| Sample aging | On for ages from 5,000 through 6,999 ms at the time of the poll. This flag does not count down between polls. |
| All muted | On when every connected channel is muted. Off can include a partially muted pair. |
| Dimmed | The controller’s current Dim state. |
| Demo commands enabled | On when the server allows Demo commands and is ready to accept one. It can turn off while the controller is busy. |

The [sensor](https://www.home-assistant.io/integrations/sensor.rest/) and [binary sensor](https://www.home-assistant.io/integrations/binary_sensor.rest/) templates check connection, mode, age and the [type of each field](https://www.home-assistant.io/docs/templating/types/). Missing trims stay unavailable. A real 0 dB reading is valid. An invalid age or one of seven seconds or more makes the reading unavailable. HTTP `503` indicates a stale or disconnected session. Check the desktop before using the readings. A stored trim cannot establish sound pressure at the listening position.

[Studio automation](STUDIO.md#automate-one-target) exports a separate package for a specific simulated target. Its templates require the matching target ID in Demo. A side shared by several pairs has a trim reading only if they agree. The desktop dashboard uses the local controller’s entity IDs.

## Optional Demo actions

Start the service with **Allow Demo commands** enabled on a simulated pair, export the package again, update the authorization secret and restart Home Assistant. These [RESTful commands](https://www.home-assistant.io/integrations/rest_command/) take no parameters. They send fixed JSON requests to `POST /v1/command`. The package schedules no actions.

| Action | Requested change |
| --- | --- |
| `rest_command.adam_demo_step_down` | Decrease linked trim by one 0.5 dB step |
| `rest_command.adam_demo_step_up` | Increase linked trim by one 0.5 dB step |
| `rest_command.adam_demo_mute` and `rest_command.adam_demo_unmute` | Set or clear mute |
| `rest_command.adam_demo_dim` and `rest_command.adam_demo_undim` | Engage or release Dim |

Try **step down** once, then check the on-screen pair and the next status reading. HTTP `202` means the command entered the queue. Wait for readback before repeating a step. To return to read-only use, disable commands on the desktop and replace the Home Assistant package with a read-only export.

## Verification scope

Run `python -m unittest tests.test_homeassistant tests.test_automationui tests.test_studioauto -v` from the source tree. These tests inspect the exports, protect existing files and send all six action payloads through the local API to simulated targets. With PyYAML and Jinja2 installed, `python -m tests.check_homeassistant` parses both package modes and the dashboard, checks entity IDs and renders templates against synthetic normal, missing, malformed and stale samples. These checks cover offline generation and simulation. Operation in a Home Assistant installation and with physical monitors remains unverified.
