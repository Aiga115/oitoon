# Roles and permissions

The code never asks "is this person an admin?". It asks "does this person have the permission?".
Which role has which permission is stored in the database and edited on the admin **Roles** page.
The code is in `backend/stories/rbac.py`.

## Two kinds of accounts

Release 1 has two logins, and they stay: the normal one and the admin one. So a role is either for
readers' accounts or for staff accounts. Giving someone a staff role turns their account into a
staff account, and giving them a normal role turns it back.

## Roles at the start

| Role | Account | May do |
|---|---|---|
| reader | normal | rate, comment, vote, report, follow |
| author | normal | everything a reader may, and write stories |
| moderator | staff | review held items, delete comments, manage stories, read the rule log |
| admin | staff | every staff permission |

An account nobody gave a role to is an author, or an admin if it is a staff account. So accounts
made before this feature keep working.

## Protections

- The admin role cannot be changed, so nobody can lock everyone out.
- Nobody can change their own role, or the role of a superuser.
- Nobody can give, remove or edit a staff permission they do not have themselves.
- An account with stories or comments cannot become staff.
- Built-in roles cannot be deleted. Other roles can be deleted when nobody has them.
- You can always delete your own story or comment, even if your role no longer lets you write.
