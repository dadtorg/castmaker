---
title: Review and organise images
description: Compare a shot's pictures, keep the best one, correct one detail, and export a set.
sidebar:
  order: 8
---

# Review and organise images

GALLERY shows the pictures of your scene shots, grouped by set, with every version of each shot kept. Character portraits and outfit plates appear in SETTINGS → HISTORY, which is the place to look when a picture is missing from the gallery. Open any picture to see it large and step through its neighbours.

![Gallery page with its grouping and layout controls and no sets yet.](../../../../assets/screenshots/gallery.png)

The example gallery is empty, so the screenshot shows only its navigation and layout controls.

## Choose a picture

The revision rail under a shot compares all of its pictures. When several new pictures arrive for one shot, CHOOSE 1 OF followed by their number opens a side-by-side choice; pick the one to keep, or choose NONE OF THESE to decide later while keeping all of them.

Stars mark pictures or sets you want to find again, and the gallery can show starred pictures only. In the viewer, the arrow keys step between pictures, Space adds or removes a star and Escape closes the viewer. While a text field has the focus, use the on-screen buttons, because typing in the field takes those keys.

## Build a set from frames of any set

BUILD in the gallery lets you click frames from any set. A picked frame keeps full strength and gains a thin amber frame, and the frames go into the new set in the order you click them. The floating BUILD button opens CREATE STAR with those frames ([Create scenes and shots](scenes.md#build-a-set-from-starred-frames)). Escape cancels and Enter builds.

## Browse every frame by its tags

DATASET, beside GALLERY, shows every frame of the theme's live sets with the tags that describe it: the character, what they wear, the camera and the pose. The TAGS drawer groups the tags in tabs. Click values to filter. The frames that carry every value you picked come first under EXACT, the frames that miss one follow under CLOSE, and every other frame stays after them, faded. Rest the pointer on a frame to see it larger, and click it to open it full screen. More like this in the full-screen view takes that frame's tags as the filter.

The tags come from what the set asked for (Free), or from the finished picture itself (Qwen). SETTINGS → SETUP → DEFAULTS PER THEME chooses per theme in the DATASET TAGS column. Qwen reads pictures through OpenRouter, at about a tenth of a cent each. With a writer on your own computer, DATASET uses Free and sends no picture anywhere.

## Correct one detail

Open NOTE or CHANGE ONE THING and describe a single correction, such as "Turn the map so its folded edge points toward the gate." The writer receives the current prompt together with your note, writes a revised prompt, and the new picture is drawn from it.

When EDIT OR ORIGINAL appears, compare the two pictures and choose KEEP THE EDIT or KEEP THE ORIGINAL. Keeping the original puts back the previous prompt; keeping the edit makes the revised prompt and the new picture current. Both pictures stay in the shot's history.

Use RE-RENDER for another picture from the same prompt, or the three-seed control for three pictures at once; each uses a new seed, which changes the pose and composition. Use WRITE & RENDER when the prompt itself should be rewritten first, because a new seed cannot correct a description that asks for the wrong thing.

## Organise and export

ORGANISE creates labels and sets their order. Tag pictures or whole sets with a label; removing a label keeps the pictures, and exported file names follow the label order.

EXPORT on a set downloads its full-resolution pictures as a ZIP file with a contact sheet. The export removes the hidden information that renderers embed in image files, such as the prompt and workflow, while file names and everything visible in the pictures remain, so look through an export before sharing it.

The gallery's removal controls differ in reach. Removing a set from the board keeps its files, while deleting a picture or a shot removes its versions, history and files. Read the confirmation for the exact scope, and make a backup first when in doubt ([Settings and backups](settings.md#back-up-your-library)).
