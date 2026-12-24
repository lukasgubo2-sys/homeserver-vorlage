# ESPHome mit virtuellem Bildschirm: baut das Display als normales Programm und macht Bildschirmfotos.
FROM ghcr.io/esphome/esphome:stable
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends libsdl2-dev xvfb xauth x11-utils imagemagick procps xdotool \
    && rm -rf /var/lib/apt/lists/*
