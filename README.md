> **Note:** This project is no longer actively developed. The code and releases stay available.

# Export Proof

The model looks right in Blender. In Unity, Godot or Unreal it has holes, the wrong size, or no texture. Export Proof finds that before you export, and repairs most of it with one click.

![The panel beside a lighthouse whose wrong faces are painted red](docs/found.png)

[![CI](https://github.com/z00mggwp/exportproof/actions/workflows/ci.yml/badge.svg)](https://github.com/z00mggwp/exportproof/actions/workflows/ci.yml)

## Install

Download `exportproof.zip` from the [latest release](https://github.com/z00mggwp/exportproof/releases/latest) and drag it into Blender 4.2 or newer. Then press `N` in the 3D view, open the tab **Export Proof** and press **Check**.

## What it finds

| | In the engine | Repairs it |
| --- | --- | --- |
| Faces point the wrong way | they are invisible | yes |
| Mirrored by a negative scale | inside out, or wrong light | yes |
| Scale is not applied | physics, animations and child objects get the wrong size | yes |
| Faces without area | black spots | yes |
| Image file is missing | pink or white model | no |
| Texture, but no UV map | a single color | no |
| Noise and other generated textures | only images are exported | no, bake them |
| Vertices follow no bone | they stay behind when the character moves | no |
| More than 4 bones on a vertex | joints bend differently | yes |
| Loose vertices | disturb colliders | yes |
| Part is inside out | right for a room, wrong for the rest | yes, when you say so |
| Unusual size, below 5 mm or above 2 km | check the units | no |

**Check** changes nothing. **Fix all** repairs only what is surely wrong, and what may be meant like this waits for you. `Ctrl Z` takes everything back.

It does not apply the scale where that would change your model: with modifiers such as Bevel, shared meshes, animations, skeletons or child objects. It says so instead.

Click on a problem to look at it. The wrong faces are then selected in edit mode.

## Good to know

- It looks at the mesh before modifiers. What a modifier breaks is not found.
- In an open surface nobody can say what is outside. There, the few faces against the many count as wrong.
- Every change is tested in Blender 4.2 and 5.3, including an export to glTF. The engines themselves are not part of the tests.

GPL-3.0-or-later, as add-ons for Blender have to be, see [LICENSE](LICENSE).
