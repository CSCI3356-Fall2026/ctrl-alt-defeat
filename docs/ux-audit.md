# Eagle Bridge: student journey audit

Reviewed November 17, 2026, on the local `codex/coffee-chat-messaging` branch. The audit itself changed no application behavior. Subsequent implementation is summarized below.

## Implementation follow-up

After this audit, the signed-out listing login path and return destination were fixed. The destination survives simulated Google sign-in and required profile completion; external/authentication-loop destinations are rejected. Student-facing mentor setup was also added under My Profile, with account identity reuse, current junior/senior eligibility, editable experience, topics, availability, directory opt-in, and request pausing. The baseline findings below document the earlier audit state. Other findings remain outstanding. On November 18 the user dropped marketplace holds/reservations: multiple buyers may inquire, and the seller marks the item sold when unavailable. The updated automated suite passes 150 tests.

## Scope and evidence

This is a review of the routes, views, services, models, templates, and JavaScript, plus 14 request-level journey checks using two synthetic students. Those checks ran against the local Django application inside a database transaction that was rolled back. They did not contact real students or leave test accounts, listings, requests, or messages behind.

Reproduction results are in `docs/ux-audit-evidence.json`. These are not observations of real students using the product. Browser usability testing, phone testing, screen reader testing, and real Google sign-in still need separate verification. The previously run suite of 134 automated tests checks supported behaviors; it does not establish that the whole experience is complete.

## Main conclusion

The app has useful individual components, but the transitions between them do not consistently complete the student's goal. The primary marketplace entry point should be the item the student wants. The Messaging tab should let them resume that inquiry, not require them to reconstruct it by selecting a person and item again.

The newer inbox composer is a secondary entry point. It does not resolve the connection-request detour from the listing itself.

## Marketplace: intended buyer and seller journeys

### Buying

1. Browse available items and filter by category, condition, and price.
2. Open an item and see its photos, price, description, seller, and availability.
3. Select **Message seller**, with the item already identified and a first-message field immediately available.
4. Send a valid first inquiry about this item. Multiple buyers may privately inquire; a message does not reserve the item.
5. Stay in the item-linked Marketplace conversation. Keep the item card, current price/availability, and next actions visible.
6. The seller receives an item-linked inquiry and can respond directly.
7. The seller marks the item sold when unavailable; the listing and related chats show its current status.

Students should not need to know the seller's email, search the Connections page, or select the listing again in a generic inbox form.

### Selling

1. Create a listing, receive a clear publication confirmation, and see the listing as others will see it.
2. Find it again under **My listings**, rather than searching the full marketplace.
3. Receive an inquiry naming the item and buyer; open the exact thread.
4. Respond to interested buyers in private item-linked conversations.
5. Mark the item sold when it is no longer available; its status is visible in the listing and related chats.

It is correct that the seller cannot message themselves. Their own listing should show **Manage listing**, **View inquiries**, and its availability, with an explanation when no buyer has contacted them.

## Prioritized findings

| Priority | Student goal | Current behavior and evidence | What should change |
| --- | --- | --- | --- |
| P0 | Open a shared listing while signed out | Marketplace views use the default login URL, which redirects to `/accounts/login/`; that route returns 404. Reproduced by a signed-out request. | Route to the real sign-in page and preserve a safe return destination through Google sign-in and profile completion. |
| P0 | Set email/clubs visibility to Only me | Profile template offers both settings, but the profile model has no corresponding fields and the save handler ignores them. Messaging and Connections display email without consulting such a preference. | Persist and enforce the settings everywhere they apply, or remove the controls until they work. A privacy choice must accurately describe actual behavior. |
| P1 | Ask about a listing | **Contact Seller** submits a social connection request for unconnected students. No message is collected or saved. Reproduced: pending connection, zero messages. | Provide an item-led inquiry flow. Resolve the existing course rule that only accepted connections can message: either allow listing-scoped inquiries or explicitly collect an inquiry request and approval without forcing students to reconstruct the task. |
| P1 | Continue after seller acceptance | Acceptance from Connections redirects to Connections, creates no message, and does not open the item thread. Reproduced. | Give the seller an item-linked action and take the buyer back to that exact inquiry when approved. Persist the initial inquiry and context. |
| P1 | Discuss separate products with the same seller | Conversation uniqueness is currently user pair + category. Two different items share a Marketplace thread; listing context belongs to individual messages. | Keep the item identity and availability clear in Marketplace threads; consider listing-specific conversations when multiple items between the same people would otherwise be confusing. |
| P1 | Notice a coffee chat request as a mentor | Coffee requests appear on their dedicated requests page but are absent from the notifications count and page. Reproduced. | Show incoming coffee requests in notifications and give mentors a direct **Review request** action. Notify students when requests are accepted or declined. |
| P1 | Become a mentor without an administrator | Mentor models and seeded/admin-managed mentors exist, but there is no student-facing create/edit/opt-in workflow. | Add optional mentor settings linked to the account profile. Reuse identity fields and let mentors manage experience and availability. |
| P1 | Join or inspect a particular club | “My Clubs” is hardcoded. Distinct club IDs return the same Computer Science Club details. Search/join/create controls are disabled or lack persistence. | Until membership exists, identify these as previews. Implement actual organization, membership, and detail lookup before treating them as student-owned clubs. |
| P1 | Find and RSVP to an event | Events is a sample preview with RSVP disabled. Home reads event records but does not link to individual event details; its “upcoming” queryset includes past events. | Deliver a real upcoming list → event detail → RSVP → saved attendance journey, or clearly bound the preview. Filter dates and use campus-local time. |
| P2 | Resume an accepted coffee chat after disconnecting | The request remains accepted, but the chat says the mentor must accept it. Reproduced after removing the social connection. | Distinguish “request pending” from “connection removed”; offer the correct recovery action. Do not ask for acceptance that already occurred. |
| P2 | Withdraw an unanswered coffee request | Pending requests have no cancellation action and prevent another request. Accepted requests have no scheduled/completed/cancelled lifecycle. | Allow cancellation and show an actionable status. Add meeting proposals and completion only as part of an agreed workflow. |
| P2 | Tell why a social connection request is still pending | Declined requests intentionally look like “Request sent”/“Waiting for a reply” to their sender indefinitely. | Decide whether to display a neutral closed/expired state or use a deliberate cooldown. Avoid promising a reply indefinitely. |
| P2 | Browse items that can actually be bought | The grid is titled “Available Listings” but includes sold listings; there is no availability filter. Reproduced. | Default to available items or provide clear Available/Sold filters. Show sold status in both the listing and its chats. |
| P2 | Return to/manage my own listing | Owner controls exist on item detail, but there is no My Listings destination. Editing adds photos without a photo-removal control. | Add My Listings with availability and inquiries, plus photo management. |
| P2 | Open an item seen on Home | Home item titles are plain text, and the copy incorrectly calls Marketplace a placeholder. Reproduced. | Link each card to the item and replace outdated implementation notes with useful student-facing actions. |
| P2 | Recover from invalid filters or no results | Invalid price input is silently ignored. An empty filtered marketplace encourages creating a listing rather than primarily clearing filters. | Explain invalid ranges and offer Clear filters/Change search as primary recovery actions. |
| P2 | Know whether a message is being sent or saved | New replies are polled automatically, but sending still uses a regular page form. There is no dedicated sending/retry/draft persistence state. | Add clear progress/failure/retry behavior without duplicate sends. Preserve drafts on failed navigation or reconnect. |
| P2 | Know which status changed | Polling refreshes category badges and the open thread; global sidebar badges can remain stale. | Define a consistent update policy across the thread, inbox, and navigation, including session-expiry recovery. |

P0 means a broken entry path or misleading privacy promise. P1 prevents a core journey or the requested marketplace behavior. P2 creates confusion or avoidable effort during otherwise supported tasks.

## Marketplace scope decision — November 18

Holds, reservations, exclusive buyers, and expiry rules are out of scope. Multiple buyers can privately message a seller about the same item. Sending an inquiry does not reserve it. The seller uses the existing Mark sold action when the item is no longer available.

The remaining UX goals are direct messaging from the listing, retaining the item context, showing current sold/available status in related chats, and clear recovery if an item becomes unavailable. The existing accepted-connection requirement still needs a deliberate decision for listing inquiries.

The Marketplace tab is a resume/history surface. Browse listings should remain its primary empty-state action; the direct composer is a secondary route.

## What works well already

- Marketplace cards actually link to item details, and connected buyers' Contact Seller links carry the listing ID into the composer. The subsequent message is saved under Marketplace with the item attached. This complete connected-buyer path was reproduced successfully.
- Sellers get edit/delete/sold controls on their own listing and no self-contact button. Those ownership boundaries are clear and enforced in the views.
- Search, category, price, condition, and sorting provide a useful browsing foundation. Listing forms provide validation and photo requirements.
- The three messaging categories separate general connections, sales, and mentoring. The same pair can have different histories, and notification links preserve the category.
- Coffee chat acceptance creates the connection and initial coffee message together. The database transaction prevents partially completed acceptance.
- Request validation prevents self-requests and duplicate pending/accepted coffee requests; only the intended mentor can answer.
- Read flags and notification counts come from stored message state. Reading one category does not clear the other categories' messages.
- Automatic conversation updates preserve the active draft and avoid forcing the reader to the bottom when they are looking at older messages.
- Required class year/major onboarding gives the app useful student context. The shared navigation and visual colors give most pages a recognizable identity.

## Suggested delivery order

1. Fix sign-in entry/return paths and remove or implement the false privacy controls.
2. Agree on marketplace inquiry permission. Complete listing → first inquiry → seller reply → sold, retaining item context and showing availability in both listing and chats.
3. Update Marketplace empty states, My Listings, availability filters, and contextual item cards in conversations.
4. Complete the mentor supply/request loop: mentor self-service, request notifications, cancel/recovery states, and meeting arrangement.
5. Either complete clubs/events journeys or present them consistently as previews. Correct Home so it helps students navigate to real actions.
6. Run two-account desktop/phone walkthroughs and keyboard testing; fix progress, error, and recovery states before adding optional messaging features.

## Acceptance walkthroughs to run before calling the marketplace complete

- New buyer with no social connection: open a shared listing, sign in, finish profile, return to the same item, and send an inquiry under the agreed permission rule.
- Seller: receive an item-linked inquiry, open the correct thread, reply, and mark sold; the buyer sees the change.
- Multiple buyers: each can privately inquire about an available item. No inquiry automatically reserves it.
- Seller lists two items: each conversation clearly identifies which product it concerns.
- Seller marks an item sold: the grid, detail page, and related chats show consistent availability. Define whether existing chats remain usable for pickup coordination.
- Empty/invalid message or network failure: no duplicate message; input is preserved where possible.
- Mobile and keyboard-only use: contact action, composer, validation, and return links remain discoverable and usable.

## Source map

- Listing CTAs and owner controls: `marketplace/templates/marketplace/listing_detail.html`.
- Contact/connection gating: `connections/templates/connections/includes/message_button.html`, `connections/views.py`.
- Marketplace login, filtering, and listing updates: `marketplace/views.py`.
- Conversation identity, message validation, and polling: `messaging/models.py`, `messaging/services.py`, `messaging/views.py`, `messaging/static/messaging/chat.js`.
- Profile visibility mismatch: `landing/templates/landing/profile.html`, `landing/models.py`, `landing/views.py`.
- Coffee request state and notifications: `coffeechats/services.py`, `coffeechats/views.py`, `coffeechats/templates/coffeechats/requests.html`, `notifications/services.py`.
- Placeholder clubs and events: `clubs/views.py`, `clubs/templates/clubs/`, `events/views.py`, `events/templates/events/event_preview.html`.
- Stale Home content and date selection: `landing/templates/landing/test.html`, `landing/views.py`.
