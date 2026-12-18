# wp-careful-update

Updates WordPress plugins one at a time, looks at the site after each one, and puts the old version back if something got worse.

It comes from the weekly maintenance of real sites. Most of the updates that did damage there did not end in a server error: every page still answered `200 OK`, and a form or a whole content type was gone.

Here an update drops the form from the contact page. This is real output, from the test suite:

```
WordPress 7.1.5, PHP 8.3.37, /var/www/html

Pages to compare with
  200    69729 bytes  forms: 0  http://localhost/
  200     5618 bytes  forms: 1  http://localhost/wp-login.php
  200    71967 bytes  forms: 1  http://localhost/2026/12/18/hello-world/
  200    65797 bytes  forms: 1  http://localhost/contact/
  200    69488 bytes  forms: 0  http://localhost/sample-page/

Updates on offer
  update  demo-form 1.0.0 -> 1.1.0

Backup in /var/backups/site/2026-12-18-181414
  read back and verified: 12 tables, 50 plugin files

demo-form 1.0.0 -> 1.1.0
  BROKEN: http://localhost/contact/: forms 1 -> 0
  ROLLED BACK to 1.0.0, checked again: same as before the update
  not undone in the database: column wp_demo_log.entry
  not undone in the database: option demo_form_title
  /var/backups/site/2026-12-18-181414/database.sql.gz has the old values, but importing
  it also discards everything written since: orders, comments, messages.

Stopped here: the updates after this one were not tried.
To go on without this one, add demo-form to skip in the configuration.
```

## Try it

You only need Docker. This starts a throwaway WordPress, offers it a series of updates broken on purpose, and shows what the tool does with each:

```sh
tests/integration/run.sh
```

## Use it

It runs on the server, as the user who owns the site's files, and needs Python 3.10 or later and [WP-CLI](https://wp-cli.org). There is nothing to install with pip.

```sh
cp example.ini mysite.ini                # set path and backup_dir, the rest is optional
./wp-careful-update mysite.ini           # dry run: shows the pages, the updates and the reasons to skip some
./wp-careful-update mysite.ini --apply   # backs up and updates
```

Without `--apply` nothing is changed. The exit code is 0 if all went well, 1 if an update was undone or did not install, 2 if the run stopped on an error, 3 if the site is still not right after a rollback.

## What it checks

It looks at the home page, the login page, the latest post, a page with a form, the last page edited, the WooCommerce shop, cart and a product if there are any, and the pages you add.

| Check | What it catches | Pages still answer 200? |
| --- | --- | --- |
| WordPress loads from WP-CLI | a fatal error as soon as the plugin loads, found before looking at any page | no |
| Status code | a fatal error while building a page | no |
| `</html>` is there, size not halved | blank pages, and pages cut short: in the test 94% of the page arrives | **yes** |
| Number of forms | a contact form that silently disappeared | **yes** |
| Scripts, stylesheets, title | a page that lost its assets or became a different page | **yes** |
| PHP messages in the page | warnings shown to visitors, WordPress' own error screen in any language | **yes** |
| Shortcodes, blocks, post types and taxonomies still registered | `[demo_form]` printed as text; content that vanishes from the dashboard | **yes** |
| Plugin still active | plugins that switch themselves off when they miss a requirement | **yes** |
| New fatal errors in the PHP log | errors after the page was sent, or in pages nobody looked at | **yes** |

Everything is compared with how the site was before, so problems it already had are not blamed on the update. If the home page is broken to begin with, the tool refuses to start.

The backup comes first, and it is read back: every table must be in the dump, the dump must have its closing line, and every plugin file must match the original byte by byte. Otherwise nothing is touched.

## How it is made

| File | |
| --- | --- |
| [`cli.py`](careful_update/cli.py) | the whole procedure, top to bottom: start here |
| [`checks.py`](careful_update/checks.py), [`pages.py`](careful_update/pages.py), [`logs.py`](careful_update/logs.py) | what "got worse" means |
| [`backup.py`](careful_update/backup.py) | make the backup, prove it, put one plugin back |
| [`plan.py`](careful_update/plan.py), [`config.py`](careful_update/config.py) | which updates to leave alone, and the settings |
| [`wordpress.py`](careful_update/wordpress.py), [`probe.php`](careful_update/probe.php) | the only contact with WordPress, through WP-CLI |
| [`test_updates.py`](tests/integration/test_updates.py) | the broken updates, each written as a one-line change to a small plugin |

Some choices:

- **Python with only the standard library.** The first version was a Bash script with Python and PHP inside it, and it was hard to read. Comparing pages and checking archives is easier to follow, and to test, in Python. The PHP that has to run inside WordPress is in one file.
- **When in doubt, roll back.** A false alarm costs an update postponed; a missed problem costs a broken site.
- **It stops at the first update that fails.** After that a person should have a look.
- **The old version comes back from the backup,** not from wordpress.org, so it also works for versions no longer published.
- **An interrupted run cleans up.** Ctrl-C or `kill` in the middle of the checks also puts the old version back.

## Limits

- **The database is not rolled back.** Only the plugin's files are. If the broken version changed options, tables or rows, those changes stay. The tool lists the options and columns that changed; it does *not* notice changed rows in posts or other tables. Sometimes the old version cannot work with the new data: then it says `STILL BROKEN` and exits with 3 (there is a test for this too). It never restores the dump by itself, because that would also delete the orders and comments that arrived in the meantime.
- It works on the live site. Visitors can meet the broken version for the few seconds between the update and the rollback.
- It reads HTML. It does not run JavaScript, send forms, go through a checkout or open the dashboard.
- It sees only the pages it looks at. Add the ones that matter to you in `extra_pages`.
- If PHP never re-reads changed files (`opcache.validate_timestamps=0`) the checks would see the old code.
- If the broken version kills the login page, WordPress may email the administrator about it.
- Plugins only: no themes, no WordPress core, no multisite. A plugin folder that is a symbolic link is not backed up. Old backups are not deleted.

I tested it with WordPress 7.1, PHP 8.3, MariaDB 11.8, WP-CLI 2.12 and 3.0.

## Similar tools

There are several, and one of them may suit you better:

- WordPress itself, since 6.6, rolls back a plugin after an *automatic* update if the home page has a PHP fatal error.
- [Backstep Updates](https://github.com/iam-knr/backstep-updates) is a plugin, so it also covers updates made from the dashboard. It reacts to 5xx answers and visible fatal errors.
- [wp-safe-update-runner](https://github.com/nadimtuhin/wp-safe-update-runner) is close to this one, in Bash. Its rollback restores the database too, with the trade-off described above.
- [n8n-wp-self-healing-update-agent](https://github.com/Christianzimpel/n8n-wp-self-healing-update-agent) also updates one at a time and reads the debug log, driven by n8n, with email reports and themes.
- [plugin-update-sandbox](https://github.com/femisowems/plugin-update-sandbox) does it in Local, on a copy of the site, and notes changes in the page structure.
- [ansible-collection-wp-safe-update](https://github.com/galaxias-fr/ansible-collection-wp-safe-update) looks for the text you configure in each page, and rolls back the whole virtual machine through Proxmox snapshots.

The difference, from reading them in December 2026: this one compares each page with itself, and WordPress with itself, before and after. So it undoes an update that loses a form, a shortcode or a content type without being told what to look for. If you do not need that, the others do more in other directions: themes, reports, a dashboard.

## Tests

```sh
python3 -m unittest discover -s tests/unit -t .   # a moment, no WordPress needed
tests/integration/run.sh                          # in Docker, about 3 minutes once the images are there
```

## License

[MIT](LICENSE). Written by [Ennio Cecco](https://www.enniocecco.it).
