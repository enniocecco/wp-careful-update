<?php
/**
 * Run by `wp eval-file`. Prints one line of JSON that describes the site as WordPress sees it.
 *
 * It only reads, with one exception that WordPress makes by itself: wp_update_plugins()
 * refreshes the stored list of available updates, as opening the Plugins screen does.
 */

global $wpdb, $shortcode_tags;

require_once ABSPATH . 'wp-admin/includes/plugin.php';

// Plugins, with the update WordPress offers for each of them.
wp_update_plugins();
$offers  = get_site_transient( 'update_plugins' )->response ?? array();
$plugins = array();
foreach ( get_plugins() as $file => $header ) {
	$offer     = (object) ( $offers[ $file ] ?? array() );
	$wordpress = $offer->requires ?? '';
	$php       = $offer->requires_php ?? '';
	$needs     = array_filter(
		array(
			is_wp_version_compatible( $wordpress ) ? '' : "WordPress $wordpress",
			is_php_version_compatible( $php ) ? '' : "PHP $php",
		)
	);
	$plugins[] = array(
		'slug'        => strpos( $file, '/' ) ? dirname( $file ) : basename( $file, '.php' ),
		'file'        => $file,
		'version'     => $header['Version'],
		'active'      => is_plugin_active( $file ),
		'new_version' => $offer->new_version ?? '',
		'package'     => $offer->package ?? '',
		'needs'       => implode( ' and ', $needs ),
	);
}

// Pages worth watching besides the home page: the ones where plugins usually show up.
$published = "SELECT ID FROM {$wpdb->posts} WHERE post_status = 'publish' AND post_password = '' AND ";
$ids       = array(
	$wpdb->get_var( $published . "post_type = 'post' ORDER BY ID DESC LIMIT 1" ),
	// A page whose content has a form shortcode or block: [contact-form-7], [wpforms], wp:gravityforms/form...
	$wpdb->get_var( $published . "post_type = 'page' AND post_content REGEXP '(\\\\[|wp:)[a-z0-9/_-]*form' ORDER BY ID DESC LIMIT 1" ),
	$wpdb->get_var( $published . "post_type = 'page' ORDER BY post_modified DESC LIMIT 1" ),
);
if ( class_exists( 'WooCommerce' ) ) {
	$ids[] = wc_get_page_id( 'shop' );
	$ids[] = wc_get_page_id( 'cart' );
	$ids[] = $wpdb->get_var( $published . "post_type = 'product' ORDER BY ID DESC LIMIT 1" );
}
$pages = array( home_url( '/' ), wp_login_url() );
foreach ( $ids as $id ) {
	$pages[] = $id > 0 ? get_permalink( (int) $id ) : false;
}

// What plugins add to WordPress. If one of these goes away, content that uses it stops showing.
$registered = array();
foreach ( get_post_types() as $name ) {
	$registered[] = "post type $name";
}
foreach ( get_taxonomies() as $name ) {
	$registered[] = "taxonomy $name";
}
foreach ( array_keys( $shortcode_tags ) as $name ) {
	$registered[] = "shortcode [$name]";
}
foreach ( array_keys( WP_Block_Type_Registry::get_instance()->get_all_registered() ) as $name ) {
	$registered[] = "block $name";
}

// Fingerprint of the options and of the table structure, to tell what a rollback could not undo.
// Left out: values that WordPress itself rewrites all the time.
$database = array();
$options  = $wpdb->get_results(
	"SELECT option_name, MD5(option_value) AS hash FROM {$wpdb->options}
	 WHERE option_name NOT LIKE '%\\_transient\\_%' AND option_name NOT LIKE '%.lock' AND option_name NOT LIKE '%\\_lock\\_%'
	   AND option_name NOT IN ('cron', 'recovery_keys', 'recovery_mode_email_last_sent')"
);
foreach ( $options as $option ) {
	$database[ "option {$option->option_name}" ] = $option->hash;
}
$columns = $wpdb->get_results(
	$wpdb->prepare(
		'SELECT TABLE_NAME AS t, COLUMN_NAME AS c, COLUMN_TYPE AS type FROM information_schema.COLUMNS
		 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME LIKE %s',
		$wpdb->esc_like( $wpdb->prefix ) . '%'
	)
);
foreach ( $columns as $column ) {
	$database[ "column {$column->t}.{$column->c}" ] = $column->type;
}

// Plugins may print their own warnings around this line, so it carries a marker.
echo "\nCAREFUL-UPDATE " . wp_json_encode(
	array(
		'wordpress'   => get_bloginfo( 'version' ),
		'php'         => PHP_VERSION,
		'multisite'   => is_multisite(),
		'plugins_dir' => WP_PLUGIN_DIR,
		'plugins'     => $plugins,
		'pages'       => array_values( array_unique( array_filter( $pages ) ) ),
		'registered'  => $registered,
		'database'    => $database,
	)
) . "\n";
