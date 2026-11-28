# ADR-026: Command-based menus and toolbars

Status: Accepted

## Decision

Declare user actions as commands with ID, label, description, icon, shortcut,
enabled/visible state, callback, and optional confirmation. Menus, toolbars, and
keyboard handlers resolve those same command objects.

## Consequences

Availability and behavior cannot silently diverge between interaction surfaces.
Text glyphs are original interface symbols; no proprietary icon assets are used.
