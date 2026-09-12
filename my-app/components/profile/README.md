# CineBox profiles

`/profile` loads the signed-in user through `GET /api/v1/users/me/`, and saves
changed fields using multipart `PATCH` to the same endpoint. The response only
contains a confirmation message, so the editor refetches the profile after save.
`/users/{username}` uses the public-profile endpoint and handles private (204),
missing (404), and unauthenticated (401) responses. Public pages only render
public fields, never email or account settings.

The editor supports display name, username, email, bio, avatar, timezone,
language, and privacy. First/last names are read-only in the current serializer.
Phone, addresses, account deletion, and notification preferences are omitted
because these endpoints do not provide them. Language stores an account
preference; it does not translate the interface.

The API client reuses the application's token storage, refreshes expired access
tokens once, and preserves field errors and unsaved changes. It does not send
credentials to avatar hosts. Image uploads accept JPG, PNG, and WebP up to 5 MB;
the backend remains responsible for file validation. The Next proxy supports
PATCH and preserves multipart boundaries and image-file paths.

The running Django project has no media-serving configuration. The separate
`backend-profile-avatars.patch` at the repository root adds `MEDIA_ROOT` and
`MEDIA_URL` and serves uploads in development. Apply it from the backend
repository root with `git apply --check /path/to/backend-profile-avatars.patch`,
then `git apply /path/to/backend-profile-avatars.patch`. Production must serve
that media directory through its web server or storage service. Existing files
in the old `avatars/` location need moving to `uploads/avatars/` when adopting
the new configuration. No Django files were modified by this frontend change.

The launch intro adapts the supplied expanding-logo, inset-border and light-trail
animation using CSS modules and CineBox branding. It runs once per browser
session, supports Skip/Escape, keeps content inert while visible, and skips
animation when reduced motion is requested. No styled-components dependency is
required.

Run `PLAYWRIGHT_MODULE=/path/to/playwright node scripts/profile.smoke.mjs` with
the frontend running. It uses isolated browser contexts and mock profile data,
and covers refresh, load/save, validation/discard, public/private/missing states,
guest access, responsive widths and intro behavior. Screenshots are saved to
`/private/tmp/cinebox-profile-desktop.png` and `cinebox-profile-mobile.png`.
