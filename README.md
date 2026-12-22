# Spora installer for Home Assistant

> **By invitation for now.** Anyone can install Spora, but only invited Spora
> homes can link their Home Assistant today. We will say here when it opens.

This repository holds one Home Assistant app: the **Spora installer**. It puts
the [Spora integration](https://github.com/sporanetwork-ai/spora-homeassistant)
into your Home Assistant, so you do not have to copy files or sign in to GitHub.

[Add the Spora installer to my Home Assistant](https://my.home-assistant.io/redirect/supervisor_app/?app=78aa02bb_spora_installer&repository_url=https%3A%2F%2Fgithub.com%2Fsporanetwork-ai%2Fspora-homeassistant-apps)

## What the installer does

1. Copies the Spora integration into Home Assistant's `custom_components` folder.
2. Asks you to restart Home Assistant.
3. After the restart, makes Spora appear under **Settings → Devices & services**
   as *Discovered*.
4. Waits until Spora is linked (a day at most), then stops. "Stopped" is its
   normal state: it runs only to install or update Spora.

It works only inside your Home Assistant and sends nothing to Spora. It uses
Home Assistant's interface to show its notifications and to see whether Spora
is loaded and linked; its security profile limits what it may write to Spora's
own folder, a staging folder beside it and its own temporary files.

What the integration itself does – and that it only reads – is described in
[its repository](https://github.com/sporanetwork-ai/spora-homeassistant).

## Questions and problems

Open an issue in the
[integration's repository](https://github.com/sporanetwork-ai/spora-homeassistant/issues).
**Do not post personal details.** Security problems: report them privately, as
[SECURITY.md](SECURITY.md) explains – not in an issue.

## Licence

Apache License 2.0 – see [LICENSE](LICENSE).
