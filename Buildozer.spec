[app]
title = Dark Knight
package.name = darkknight
package.domain = org.indiedev
source.dir = .
source.include_exts = py,png,jpg,jpeg,wav,mp3,ogg,ttf,atlas,json
version = 0.1

# Change 'pygame' to 'kivy' if your game is built with Kivy
requirements = python3,pygame

orientation = portrait
fullscreen = 1

# Android settings required for Google Play
android.archs = arm64-v8a, armeabi-v7a
android.api = 34
android.minapi = 21
android.accept_sdk_license = True
android.release_artifact = aab

[buildozer]
log_level = 2
warn_on_root = 0
