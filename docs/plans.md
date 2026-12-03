# Commission and subscription plans (FR-10.3)

Admin only. Code: `backend/app/routers/admin_plans.py`. Frontend: `api/adminPlans.ts`, page
`pages/admin/AdminPlansPage.tsx` (ADM-04). Table: `commission_plans` (`docs/schema.sql`).

| Call | What it does |
|---|---|
| `GET /admin/plans` | All plans, oldest first (the page sorts active ones first) |
| `POST /admin/plans` `{ name, plan_type, commission_percent, monthly_fee_poisha }` | Creates a plan (201) |
| `PUT /admin/plans/{id}` (same body) | Changes the name and the value; the type of a plan never changes |
| `PUT /admin/plans/{id}/active` `{ is_active }` | Switches a plan off or on |
| `PUT /admin/shops/{shop_id}/plan` `{ plan_id \| null }` | Gives a shop an active plan, or takes its plan away (`shops.commission_plan_id`) |

The first four answer with the whole list after the change, so the page needs no second request.
The last one answers `{ shop_id, plan_id }`.

A `commission` plan has `commission_percent` (0 to 100, two decimals) and no fee. A `subscription` plan has
`monthly_fee_poisha` (a whole number of poisha, 0 or more) and no percent. The value that does not fit the
type is stored as null. The name is 1 to 80 characters and unique whatever the letter case.

Every change writes `audit_logs`: `plan.create`, `plan.update`, `plan.activate`, `plan.deactivate`,
`shop.plan_assign` (a call that changes nothing writes nothing).

| Status | `code` | When |
|---|---|---|
| 400 | `invalid_value` | the percent or fee is missing or out of range, the name is over 80 characters, or the type of a plan is changed |
| 400 | `name_required` | the name is empty |
| 404 | `plan_not_found`, `shop_not_found` | missing (a shop that is still a draft counts as missing) |
| 409 | `name_taken` | another plan has the name |
| 409 | `plan_inactive` | the plan given to a shop is switched off |

## Not done

- Nothing takes the commission or the monthly fee from any money yet. The plan is only recorded on the shop.
  The platform also has no real payments (FR-07 is a labelled sandbox), so there is no money to take it from.
- The plans page has no way to give a plan to a shop; only the API does (`PUT /admin/shops/{id}/plan`).
- A plan in use can be switched off. The shop keeps it, and no other shop can be given it.
