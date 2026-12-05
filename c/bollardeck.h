/* SPDX-License-Identifier: Apache-2.0 */
/* bollardeck.h: the Bollawax Bollard SDK for dock firmware. The version, the wire names, and the
 * names and limits of the dock link (dock descriptor 2, a draft for Bollard v2: the dock-descriptor
 * and dock-message schemas, and bollardeck.md §20). The descriptor as structs comes later. */
#ifndef BOLLARDECK_H
#define BOLLARDECK_H

#define BOLLARDECK_SDK_VERSION "0.7.2"
#define BOLLARDECK_WIRE "bollardeck/1"

/* The dock link: each slot controller's CDC interface carries JSON lines, one object each. */
#define BOLLARDECK_DOCK_PORT "bollard-dock"         /* the CDC interface string a cart looks for */
#define BOLLARDECK_DOCK_DESCRIPTOR_VERSION 2        /* "v" in hello */
#define BOLLARDECK_DOCK_MAX_LINE 65536              /* bytes, the newline included */
#define BOLLARDECK_DOCK_KNOB_DELTA_MAX 127          /* detents in one knob message, either way */
#define BOLLARDECK_DOCK_SWAP_WAIT_MS 2000           /* a cart takes an unanswered swap_request as refused */
#define BOLLARDECK_DOCK_SWAP_SOON_MS 1500           /* after swap_soon, the dock waits this long for swap_ready */
#define BOLLARDECK_DOCK_FORCE_HOLD_MS 2000          /* a lamp held this long swaps at once */
/* "t" from the dock: hello, swap_soon, swap, link, display, other_colour, knob. From the cart: colour,
 * swap_request, swap_ready. The three buttons stay key lines ("<button> <hold_ms> [release_ms]",
 * "<button> down [t_ms]"), sent to the cart on screen only. */

#endif /* BOLLARDECK_H */
