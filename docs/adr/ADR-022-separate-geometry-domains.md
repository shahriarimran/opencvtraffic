# ADR-022: Separate camera and engineering geometry

Status: Accepted

Camera geometry remains in pixel or normalized-image coordinates. Physical
widths, lengths, gradients, radii, speeds, and crossings are explicit
engineering inputs. No implicit pixel-to-metre conversion is permitted.
