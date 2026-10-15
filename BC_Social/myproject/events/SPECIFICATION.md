# Critical Requirement 5: Events and RSVPs
**Responsible team member:** Baeram Alfreh
**Project:** Eagle Bridge — Ctrl Alt Defeat
**Delivery:** 2

## Purpose and users
Events help BC students discover campus activities and participate with their connections. Verified students and authorized club/community accounts can create events. Signed-in BC students can view events and RSVP. Club-account authorization depends on the team's account design and is not implemented in this scaffold.

## Required behavior
Critical Requirement 5 requires a title, date/time, location, and short description for each event. Published events appear in the shared feed, where students can open the detail page and RSVP. Delivery 1 also requires the detail page to show which of the viewer's accepted connections are attending. The finished system uses the team's BC-only Google authentication and profile-completion rules.

## Main user flows
**Create:** A verified user chooses Create Event, enters the required fields, and selects Post. The system validates the input, associates the event with the authenticated creator, saves it, and makes it available in the feed and detail page. An authorized club representative can publish for a club when that account support exists.

**View and RSVP:** A student opens an event from the feed, reads its title, date/time, location and description, and sees accepted connections attending. Selecting RSVP saves attendance and displays confirmation. Refreshing the page retains that attendance state.

## Proposed rules and alternate flows
These are team design choices for approval, rather than additional requirements stated verbatim in the assignment:
- Reject blank or whitespace-only required fields. Limit titles to 200 characters and locations to 255 characters, matching the model.
- Require a future event date/time when creating an event. Display dates in America/New_York, including daylight-saving changes.
- Permit one RSVP per student per event. Repeated requests must not create duplicates.
- Allow a student to cancel their own RSVP; remove that attendance record and update the display.
- Disallow new RSVPs after the event starts. Explain why the action is unavailable.
- Redirect unauthenticated users to the team's login flow before protected actions. Derive the creator/student from the authenticated session, not a submitted user ID.
- If an event no longer exists, show an unavailable message without saving an RSVP.
- Preserve entered values after validation errors. Interrupted draft recovery is a project-wide nonfunctional requirement; its storage and expiry policy still need team agreement.
- Do not expose private profile information or identify non-connections in the connections-attending section.

## Information saved
**Event:** ID, title, date_time, location, description, creator (user reference), created_at. Events are ordered by date_time.

**RSVP:** ID, event reference, student reference, created_at. A database constraint makes the event/student pair unique. The current model deletes related RSVPs when their event or student is deleted. Club ownership needs an agreed extension if club accounts do not use the shared user model.

## Acceptance criteria for the completed feature
1. Given an authenticated eligible creator and valid required fields, publishing saves the event and displays it in the shared feed.
2. Missing or whitespace-only required input displays a clear field error and preserves other entered values without creating an event.
3. An event detail page displays all required information and only accepted connections in its connections-attending section.
4. An eligible student's RSVP creates one attendance record and displays confirmation that survives refresh.
5. Repeated RSVP requests never create a second record for the same event/student pair.
6. Canceling an RSVP removes only the requesting student's attendance (proposed behavior).
7. Unauthenticated requests cannot create events or RSVPs; forged creator/student IDs cannot impersonate another user.
8. An unavailable event or an event that has started cannot receive a new RSVP under the proposed rules.
9. An interrupted event draft can be recovered under the team's agreed draft policy.
10. A new RSVP supplies the information needed by Requirement 8 to notify the event creator; delivery of that notification belongs to the notifications feature.

## Dependencies and design decisions
Authentication and profile setup determine eligibility. The feed provides discovery; connections determine which attendees can be displayed; notifications handle creator alerts. Required information is grouped together so students can quickly decide whether to attend. A single RSVP action keeps participation simple. The preview uses the team's cream, white, and maroon styling, but has not been checked against a full Delivery 1 event prototype. Compare and justify changes before presenting it as the final agreed interface.

## Delivery 2 implementation status
Implemented: Event and RSVP model definitions, their existing migration, a unique event/student database constraint, URL routing, and a responsive static event preview at /events/.

Not implemented: live event creation, real event queries in the template, working RSVP/cancel actions, authentication enforcement on this preview, club authorization, feed/connection/notification integration, date validation, and draft recovery. The preview is publicly reachable for demonstration and contains only explicitly labeled sample information. Models alone do not enforce all the intended application rules above.

The team's required live demonstration remains the working landing page and BC Google OAuth, owned by other teammates. This specification is one of the report's three eligible critical requirements. Landing-page screenshots must still be supplied by the landing-page owner.
