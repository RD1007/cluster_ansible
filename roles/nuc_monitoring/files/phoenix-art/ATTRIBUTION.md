# Phoenix bird pattern

Original: Craftsmanspace, submitted by Ceh Jan, based on an illustration in
*Traditional methods of pattern designing; an introduction to the study of the
decorative art* (1910).

Source: https://www.craftsmanspace.com/free-patterns/phoenix-bird-pattern.html
Download: https://www.craftsmanspace.com/sites/default/files/free-patterns-download/phoenix_bird_pattern.svg
License: CC0 1.0 — https://creativecommons.org/publicdomain/zero/1.0/
Original SVG SHA256: `17cb40aa2373b12e30c6bfd4cbb5540b0d9f0a04e1a6123926cd4a3f2013cc0e`

`original.svg` is the downloaded original, unchanged. The remaining SVGs are
prepared by `scripts/build-phoenix-art.py`: crop to the filled version, preserve
its original paths as a mask, and clip eight wing regions for metric-driven color.
There is no generated or replacement phoenix artwork. The SVG overlays use
Grafana's built-in Canvas icon coloring; no plugins or scripts are installed in
Grafana, and HTML/SVG sanitization remains enabled.

Left wing: cxl05 GPUs 0–3. Right wing: cxl07 GPUs 0–3. Amber brightness follows GPU
utilization; grey is the missing-data fallback. This is GPU activity, not a thermal
or power warning. Existing safety thresholds and alerts are unchanged.

## Georgia Tech mark

`georgia-tech-original.svg` is the interlocking GT mark attributed to the Georgia
Institute of Technology, from Wikimedia Commons (source: Georgia Tech's licensing
art sheet). It is a trademark of Georgia Tech and is not covered by the phoenix's
CC0 dedication. The original logo paths and colors are unchanged in
`georgia-tech.svg`; only the blank outer viewport is cropped for display sizing.

Source: https://commons.wikimedia.org/wiki/File:Georgia_Tech_Yellow_Jackets_logo.svg
Original download: https://upload.wikimedia.org/wikipedia/commons/b/bf/Georgia_Tech_Yellow_Jackets_logo.svg
Georgia Tech brand resources: https://brand.gatech.edu/brand-assets/logos

Both marks have blank margins trimmed and retain their original aspect ratios.
Their display sizes are maintained in the booth dashboard; the phoenix is now
15% taller than the GT mark. Both are centered in matching corner tiles around
the centered Team Power field.
