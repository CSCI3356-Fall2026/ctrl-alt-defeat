# Delivery 6, Role 2: Development Methodology

Eagle Bridge was built as a Django application and integrated through GitHub. The repository is `CSCI3356-Fall2026/ctrl-alt-defeat`. Work ran from the initial project commit on September 28, 2026, through December 7, 2026. Each course delivery was split into roles. A person built their role on a branch, opened a pull request, and merged it into `main` after the branch was up to date.

## Tools

The application is Django 6.1.2 on Python. Local data is SQLite (`db.sqlite3`), which is created by `python manage.py migrate` and is not committed. Uploaded photos use Pillow. Sign-in uses Google OAuth through `google-auth-oauthlib`, limited to verified `@bc.edu` accounts. The Google client file, `credentials.json`, stays on each developer’s machine. Pages use Django templates, Bootstrap, and app-specific CSS. Automated checks are Django’s test runner, run against a temporary test database.

The app is started from `BC_Social/myproject`:

```sh
python manage.py migrate
python manage.py runserver 127.0.0.1:8000
```

## Planning and task distribution

Planning followed the delivery schedule. At the start of a delivery the team assigned numbered roles, and each role became one branch and one pull request. Branches were named for the feature or the author, such as `baeram-events-backend`, `clubs-backend`, `marketplace-delivery4`, and `delivery6-ui-improvements`. `main` was the shared copy. A developer pulled `main` before continuing so a new role was built on the latest group work.

The commit history lines up with those roles:

- Baeram Alfreh built the signed-in home navigation, in-app notifications, event creation and RSVPs, attendee counts, and event admin invites.
- Zhongyuan Jiang built the landing page, the clubs pages and backend, club events, and transferring club leadership.
- Sophia Tsepenyuk built marketplace listing rules, coffee-chat messaging, the home dashboard, and the later Events and Messaging polish.
- Trevor Lavallee built Google sign-in, the profile backend, and showing a student’s clubs on the profile.
- Binchl built the marketplace pages, marketplace messaging, the Events layout, and the Delivery 6 interface polish.
- Owen Friedman built the `@bc.edu` sign-in restriction and required profile, Coffee Chats, and the connections and messaging rules.

The repository does not record a standing meeting time. Coordination that is visible in the project is the role list for each delivery and the pull requests on GitHub.

## How a change was integrated

A typical change stayed on its own branch until the behavior and tests were in place. The events backend is one example. The branch `baeram-events-backend` added creation, editing, deletion, a single RSVP per student, and one organizer notification per RSVP. That work was merged as pull request #16. A later commit on the same branch added the public “going” count, the creator-only attendee list, and admin invites, and was merged as pull request #19. Other features followed the same path: clubs through pull requests #15, #21, and #22, marketplace through #7 and #12, and notifications through #13.

After a merge, the next person pulled `main` and ran `python manage.py migrate` before using the new code. That kept one database schema for the group. Tests for a feature lived next to that feature, including events, notifications, clubs, marketplace, connections, and coffee chats.
