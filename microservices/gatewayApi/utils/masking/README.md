# Secret masking rules

`rules.json` and `cases.json` are copied from `bcgov/api-services-portal`
`feeds/kong/masking/`. That directory is the source of truth. Change the rules
there first, then copy both files here and run the gatewayApi masking tests.
CI diffs these two files against that directory on the Portal `dev` branch.
