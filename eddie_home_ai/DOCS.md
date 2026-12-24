# Setup

Leave Protection Mode enabled. Start the app, enable Show in sidebar and open the web interface. Follow Setup. Verify paid Google billing before entering a dedicated, restricted API key. Review usage limits before saving. Do not share the key.

Install the [companion](https://github.com/308westhickoryhills-design/Eddie_Home_AI_Integration) using Home Assistant Marketplace. Restart Core, then add Eddie Home AI in Devices & services. Pair using the token from Diagnostics and the app's actual internal hostname shown on its Info page. Keep your usual assistant preferred during testing. Use only approved exposed entities; do not enable global local-command bypass on Eddie's pipeline.

Existing local app users must not uninstall the local app as an upgrade step: settings, pairing and usage history are app-specific. Use an encrypted backup and a supervised migration before retiring an existing backend.

## Local Phrase Manager

Update the companion to v0.1.5 or newer, wait for Assist to connect, then open Phrases. Select a predefined action and enter a new exact phrase of at least two words. Existing command forms are reserved to avoid changing their meaning. Add or remove shortcuts immediately; no restart. TV commands only act on an approved exposed television in the originating room with the required supported feature. Approve the correct TV in Permissions before testing. Read-only energy aliases require approved mappings. A new default personality is available using the button in AI settings; review and Save settings to apply it.
