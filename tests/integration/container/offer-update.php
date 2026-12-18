<?php
/**
 * Stands in for wordpress.org: offers the update described in offer.json for the demo plugin.
 * From there on WordPress does what it always does: download, unpack, replace.
 */
add_filter(
	'site_transient_update_plugins',
	function ( $updates ) {
		$offer = WP_CONTENT_DIR . '/test-updates/offer.json';
		if ( is_object( $updates ) && file_exists( $offer ) ) {
			$updates->response['demo-form/demo-form.php'] = json_decode( file_get_contents( $offer ) );
		}
		return $updates;
	}
);
