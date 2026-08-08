# WhatItMeans

An offline-first Windows system tray application that displays the definition of any highlighted English word when the user presses `Ctrl + Shift + D`.

## Problem & Solution
Users often need to look up word definitions while reading documents, browsing the web, or writing text. Switching to a browser or dictionary app breaks focus. "WhatItMeans" solves this by providing a global hotkey that captures the selected text and instantly shows its definition in an unobtrusive, always-on-top popup at the mouse cursor.

## Target Audience
Writers, readers, developers, students, and professionals who frequently need word definitions on Windows and want a fast, offline, and privacy-respecting tool.

## Core Features
- Global hotkey (`Ctrl + Shift + D`) working across all Windows apps.
- Instant, unobtrusive Tkinter popup at the mouse cursor.
- 100% offline functionality (downloads dictionary JSON once, uses local copy thereafter).
- System tray integration for background execution.
- Optional Windows startup execution.

## Success Metrics
- Starts up in <200ms when dictionary is present.
- Uses ~0% CPU at idle.
- Zero network requests after initial setup.
- Popup renders instantly with proper wrapping and typography.
