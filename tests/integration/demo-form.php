<?php
/**
 * Plugin Name: Demo Form
 * Version: 1.0.0
 */

add_shortcode( 'demo_form', 'demo_form_show' );

function demo_form_show() {
	$title = trim( get_option( 'demo_form_title', 'Contact us' ) );
	return '<form method="post"><h2>' . esc_html( $title ) . '</h2><input name="email"><button>Send</button></form>';
}

add_action( 'init', 'demo_form_register_messages' );

function demo_form_register_messages() {
	register_post_type( 'demo_message', array( 'public' => true ) );
}
