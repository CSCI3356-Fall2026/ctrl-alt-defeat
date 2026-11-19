# Coffee chats and messaging categories

Coffee chat requests require a signed-in student and an active mentor who has opted in and is accepting requests. A note of 1–500 characters is required. The same student cannot create another request while one is pending or accepted. Only the requested mentor can answer, using a CSRF-protected POST.

Acceptance connects the students and adds the request note to their Coffee Chats conversation in one transaction. Declining does not create a connection or send a message. Both students can open sent/received requests from Coffee Chats or the Coffee Chats messaging tab.

## Conversations

`Conversation.category` is one of `connections`, `marketplace`, or `coffee_chats`. There is one conversation per ordered pair of users per category, enforced by a database constraint. Messages belong to a conversation. The same pair can therefore have three separate histories.

- General messages use Connections by default.
- Contact Seller links with a listing use Marketplace. Replies retain the category without requiring the listing to be resubmitted. A listing must belong to one of the participants.
- Coffee Chats requires an accepted CoffeeChatRequest as well as an accepted connection.
- Notification links preserve the category. Opening a conversation only marks that conversation's incoming messages read. Global notification counts still include all categories.

Migration `messaging.0005_conversation_categories` moves existing messages with a listing into Marketplace conversations, preserving message IDs, timestamps, and read flags. Existing messages without a listing remain in Connections because their purpose cannot reliably be inferred. The reverse migration merges histories without deleting messages.

## Run locally

From `BC_Social/myproject`, use the existing Python environment with the project's dependencies installed:

```sh
python manage.py migrate
python manage.py seed_mentors
python manage.py runserver 127.0.0.1:8000
```

Open http://127.0.0.1:8000/ and sign in with a verified BC Google account. Local OAuth credentials must be available in `credentials.json`, with the callback `http://127.0.0.1:8000/google/callback/` configured in Google. New accounts must complete their class year and major.

The seeded mentors are sample records; they cannot accept requests themselves through Google. To exercise acceptance interactively, use two BC accounts and let an eligible junior/senior choose My Profile → Become a mentor. Automated tests exercise the full request, acceptance, and messaging workflow with separate students.

Open conversations check for new replies every five seconds while the page is visible. The history, conversation list, and tab badges update without replacing the reply form, so drafts stay intact. If a request fails, the screen shows a reconnecting status and retries. Sending uses the normal CSRF-protected form. Command/Ctrl + Enter submits a reply. There is no email or push notification delivery in this change.

The Marketplace tab includes a new-conversation form: choose an accepted connection, an available listing owned by either participant, and a message. Conversations can also start from Contact Seller on a listing. Search filters the conversation list by participant name or email.

## Verify

```sh
python manage.py test --noinput
python manage.py makemigrations --check --dry-run
```

The suite covers category separation, reply routing, authorization, accepted-request gating, unread counts, notification links, request validation, transactional rollback, and migration preservation.


## Mentor self-service and shared listing sign-in

My Profile offers Become a mentor for current juniors/seniors and Manage mentoring for existing mentor records. Settings reuse account identity and synchronize class year/major after account edits. Mentors can add/edit/remove experience (at least one remains), share topics and general availability, hide their directory profile, and pause requests. Availability describes typical meeting times; this does not implement calendar booking.

Signed-out Marketplace requests use the real landing/sign-in page. A safe internal return destination is retained in the session through Google sign-in and profile completion, then consumed after successful onboarding. Profile-completion middleware also preserves the original destination for already signed-in students. Unsafe external URLs and authentication-loop destinations are ignored.

Run migrations before opening the new mentor settings page; coffeechats.0002_mentor_availability adds the availability field.
