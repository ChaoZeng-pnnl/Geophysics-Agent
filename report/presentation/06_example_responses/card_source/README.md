# Figure 10 source: literature figure card

`card.html` reproduces the "Figures & tables from the literature" card from a live answer of
12 November 2026 (question: what PNNL-30440 shows about calcite co-precipitated with Hanford
sediment and SMI). Its styles are the computed styles of the live card in the deployed
frontend. Its text is the card's text. `img/fig39.png` is the corpus image the card displayed.

Render at 3x and trim (from this folder):

    /opt/google/chrome/chrome --headless=new --no-sandbox --disable-gpu --hide-scrollbars \
      --force-device-scale-factor=3 --window-size=900,760 --virtual-time-budget=8000 \
      --screenshot=card_raw.png "file://$PWD/card.html"

then crop the white margin (as in `../../render_diagrams.py`, `trim`).
