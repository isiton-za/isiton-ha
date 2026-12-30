# IsItOn? for Home Assistant

[IsItOn?](https://isiton.co.za) shows whether streets in Tshwane have power, using grid readings from homes nearby. This integration shares your home's grid readings with IsItOn.

## What it sends

- The grid status: on, off or unknown.
- The grid voltage on each phase you choose.
- The grid frequency, if you choose a frequency sensor.
- The time of the reading.

Readings go out every 5 minutes, and straight away when the grid goes off or comes back. If your internet is down, readings are kept for up to 24 hours and sent when the connection returns.

The integration only sends readings out, to `https://isiton.co.za`. It never sends sensor names or anything about your other devices, and nothing can be sent back into Home Assistant. No inverter password or port forwarding is needed.

## Install

With HACS: open HACS in Home Assistant, search for **IsItOn?**, tap **Download**, and restart Home Assistant. Or [open it in HACS directly](https://my.home-assistant.io/redirect/hacs_repository/?owner=isiton-za&repository=isiton-ha&category=integration).

Without HACS: download the zip from [isiton.co.za/home-assistant](https://isiton.co.za/home-assistant), unzip it into `config/custom_components/`, and restart Home Assistant.

## Set up

1. Go to **Settings → Devices & services → Add integration → IsItOn?**.
2. Choose the sensors that measure the **grid**. That is your inverter's grid voltage, or an energy meter at the incoming supply (L1, plus L2 and L3 for three-phase). Don't choose load, backup, battery or solar sensors, because they stay on during a power cut. A binary "grid connected" sensor can be used if no voltage is available.
3. Enter your email address. IsItOn emails you a link that works for 3 days.
4. Open the link and choose your suburb and street. Sharing starts only then.

You can change the sensors later under **Configure**.

## What you get in Home Assistant

| Entity | Shows |
|---|---|
| Connection | waiting for the email, waiting for your street, sharing, paused or stopped |
| Grid as shared | the last grid value IsItOn received from your home |
| Last reading shared | when that was |
| Power in my suburb | IsItOn's public status for your suburb (shown once enough homes there share readings) |
| Send the confirmation email again | button, for a lost or expired link |

## How grid on/off is decided

- **On:** any chosen phase is at or above 180 V.
- **Off:** every chosen phase is below 100 V.
- **Unknown:** anything else, including a phase without a value.
- **Not sent at all:** when none of the chosen sensors has reported for 15 minutes. A missing reading is never treated as an outage.

## Stop

Remove the integration and sharing stops at once. You can also pause, change your street or stop at [isiton.co.za/me](https://isiton.co.za/me).

## Privacy

IsItOn? is responsible for your information. The full notice is on [isiton.co.za](https://isiton.co.za) (Menu → Privacy). Questions: hello@isiton.co.za.

## Licence

MIT
