# Security policy

## Reporting a vulnerability

Please do not open a public issue for a security problem.

Report it privately through GitHub instead: on the repository's
**Security** tab, choose **Report a vulnerability**
(<https://github.com/QACompanyNL/portwright/security/advisories/new>).
Only the maintainers see the report.

Include what you can of: the affected version (`portwright version`), the
input that triggers it, and what happens. You will get an answer within
five working days.

## Scope

Portwright reads test files and writes converted ones; it makes no network
calls and runs none of the code it converts. Reports of interest include a
crafted input that makes portwright write outside the output path, or
execute code while converting.

## Supported versions

Fixes go into the latest release only.
