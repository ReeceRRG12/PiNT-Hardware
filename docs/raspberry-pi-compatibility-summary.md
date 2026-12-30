# Which Raspberry Pi should I use?

**Choose a Raspberry Pi 4 Model B.** It is the only model physically confirmed for PiNT Hardware and the only one the v0.8.6 installer accepts. Use Raspberry Pi OS Lite 64-bit, Bookworm or Trixie, on a spare card.

The physical checks used a Pi 4B Rev 1.5 with Trixie, most recently on PiNT v0.7.1. **v0.8.5 passed virtual Linux checks. v0.8.6 has not had them yet, and neither version has been tested on a physical Pi.**

Every other model is untested and excluded by the v0.8.6 installer.

| Raspberry Pi | Built-in Ethernet | PiNT status |
| --- | --- | --- |
| 4 Model B | Gigabit | Confirmed on earlier builds. Phone, touchscreen, LLDP, wired lease and Link tools checked. |
| 5, 400, 500, 500+ | Gigabit | Untested. Built-in Wi-Fi and Ethernet make them candidates for future checks. |
| 3 Model B+ | Gigabit over USB 2 | Untested. Raspberry Pi quotes a maximum of about 300 Mbit/s. |
| 3 Model B | 100 Mbit/s | Untested. Built-in 2.4 GHz Wi-Fi. |
| 3 Model A+, Zero 2 W | None | Untested. Both need a compatible USB Ethernet adaptor. Use the OTG data port on Zero 2 W. |
| 2 Model B | 100 Mbit/s | Unsupported. No Wi-Fi. Later 64-bit CPUs do not remove the installer restriction. |
| Pi 1, Zero, Zero W and WH | 100 Mbit/s on Pi 1 B and B+ only | Unsupported 32-bit CPUs. |
| Compute Modules | Gigabit on CM4 and CM5 with a suitable carrier | Untested. Check the carrier and wireless option. CM Zero, CM1, CM3, CM3+ and CM4S need external Ethernet. |
| Pico and Pico 2 families | None | Microcontrollers. They cannot run the required Linux software. |

**Link speed does not guarantee throughput.** The graph shows observed traffic. The optional wired iPerf3 endpoint has passed virtual link checks only. No physical Pi throughput figure is confirmed.

[PiNT bench evidence](https://github.com/ReeceRRG12/PiNT-Hardware/blob/v0.8.6/docs/bench.md) · [Raspberry Pi network specifications](https://www.raspberrypi.com/documentation/computers/getting-started.html) · [Pi 3B+ speed limit](https://www.raspberrypi.com/products/raspberry-pi-3-model-b-plus/)
