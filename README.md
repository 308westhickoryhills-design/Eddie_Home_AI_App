# Eddie Home AI app repository

Home Assistant OS amd64 backend, version 0.1.2. This is the separate release repository for the app. The [companion integration](https://github.com/308westhickoryhills-design/Eddie_Home_AI_Integration) is installed through Marketplace.

Add this repository in Settings > Apps > Install app > Repositories. **Existing local installations: do not uninstall or install a second active backend just to move repositories.** The Supervisor assigns a different app identity and hostname to remote repositories. Keep the existing local app for companion-only updates and plan a backed-up, supervised migration separately. New installations may install the app from this repository directly.

Always leave Protection Mode enabled. The app's administrative Ingress is not intended to be exposed publicly. Keep credentials and private backups out of GitHub.

## Version 0.1.1

Phrase Manager includes 146 preloaded shortcuts for music, television and energy readings. Add or remove phrases using the app dashboard; no further restart required. Use companion v0.1.5 or newer. Existing pairing, permissions, usage and provider settings are preserved. The newer family-friendly default personality can be selected in AI settings; existing custom prompts are not overwritten.

## Room Manager and voice priority

Update both the app (0.1.2) and companion (0.1.6), restarting Core once for the
companion. Keep the existing pairing, provider settings and permissions.
Open Room Manager in the administrator panel after Assist connects. Select a
registered room and satellite, then explicitly choose approved same-room
media, presence sensors (including bed occupancy), and lights or media for
vacancy handling. Profiles default disabled and monitor only.

Enable voice-priority pausing for a supported player. Eddie pauses eligible
playing media at the start of listening and resumes only when its interruption
still owns the paused state. Manual media commands or lost ownership veto
resume. Some players do not preserve the command context; these will remain
paused rather than resume unexpectedly. Grouped players and voice-satellite
media are excluded.

Start vacancy in monitor-only mode. Add quiet hours, snooze, inactivity time,
and optional dBFS sound readings. Silence alone does not establish absence.
Automatic off also requires a continuous occupancy/presence sensor. Ask-first
uses a supported Assist satellite; no affirmative response means no action.
Never approve critical equipment. Physical in-room verification is required
before unattended use. This release is administrator-only; it does not add
family accounts or extra AI calls for room events.
