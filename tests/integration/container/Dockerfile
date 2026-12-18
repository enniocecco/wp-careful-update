# A throwaway WordPress with the tool's two requirements next to it: WP-CLI and Python.
ARG WP_CLI=cli-3
FROM wordpress:${WP_CLI} AS wp-cli

FROM wordpress:7.1-php8.3-apache
RUN apt-get update \
    && apt-get install -y --no-install-recommends mariadb-client python3 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=wp-cli /usr/local/bin/wp /usr/local/bin/wp
COPY php.ini /usr/local/etc/php/conf.d/zz-test.ini
COPY offer-update.php record-mail.php /usr/src/wordpress/wp-content/mu-plugins/
RUN install -d -o www-data /var/log/php /var/backups/site
