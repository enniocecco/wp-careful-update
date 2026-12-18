<?php
/**
 * Writes down the email WordPress wants to send, instead of sending it.
 */
add_filter(
	'pre_wp_mail',
	function ( $sent, $mail ) {
		file_put_contents( '/tmp/mail.log', $mail['subject'] . "\n", FILE_APPEND );
		return true;
	},
	10,
	2
);
