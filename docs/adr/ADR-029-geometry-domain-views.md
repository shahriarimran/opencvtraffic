# ADR-029: Separate camera and engineering geometry views

Status: Accepted

## Decision

Retain explicit camera-coordinate and physical-engineering sections in the
embedded geometry editor and inspector. Never infer metres from image pixels
without an explicit calibration model.

## Consequences

Camera annotations support scene processing while measured engineering values
remain configured inputs with separate provenance.
