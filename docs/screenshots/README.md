# README screenshots

Rendered with the frame's own code (`make.py`), demo calendars in English, German and French, on free demo photos.
The photos are not in the repository; the demo photos are public domain (CC0) from Wikimedia Commons:

| Name | Commons file |
|---|---|
| `rainier_a`, `rainier_b`, `rainier_c` | `Mount Rainier - HCP - October 17, 2022 - 044 / 047 / 049 - Reflection Lake.jpg` |
| `sunset_wide` | `Juan Griego Sunset.jpg` |
| `palma` | `La Fajana beach sunset, La Palma.jpg` |
| `street` | `Quaint City Streets (Unsplash).jpg` |

Place names, dates and people in the info line are made up.

```bash
cd frame && PYTHONPATH=src .venv/bin/python ../docs/screenshots/make.py <photo dir> <out dir>
```
