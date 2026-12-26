# Operator instructions for Dawnbringer and TechShift

Follow [builder ADR 011](https://github.com/AngeliqueDawnbringer/dawnbringer-builder-setup/blob/main/docs/adr/011-operator-access.md) for commissioning scripts and instructions.

- WSL accepts full copy-paste blocks. Use Python or the browser without requiring GitHub CLI.
- Drone1 is the Debian Hyper-V builder.
- Production is a separate Debian server behind nginx, outside Hyper-V. Use console commands under 120 characters per paste. Never require inbound SSH or SCP. Use outbound HTTPS.
- Pin and verify downloads. Keep private signing keys off production. Separate installation from activation.
