from classy_coat_addons.patches.backfill_uae_vat_item_tax_fields import execute as backfill_uae_vat_item_tax_fields


def execute(dry_run=False):
	"""Frappe's Patch Log tracks patches by name only, not by content, so a
	site where backfill_uae_vat_item_tax_fields already ran before the
	Discount/Round-Off exclusion fix was added to it will never pick up that
	fix on its own - `bench migrate` just sees the name already logged and
	skips it. This is a separate, never-before-logged patch name that simply
	calls the same (now corrected) backfill again, forcing it to actually run
	on those sites. On a site where the fix was already applied some other
	way, this is a safe no-op - it just confirms 0 changes are left."""
	backfill_uae_vat_item_tax_fields(dry_run=dry_run)
