# FabOMatic backend: user manual (release 1.2.0)

**English** | **[Italiano](UI.it.md)**

This manual describes the web interface of the FabOMatic backend. It covers release 1.2.0 (see [Release notes](#release-notes)). The screenshots show a demonstration database.

## Contents

- [Authentication](#authentication)
- [Menu](#menu)
- [Machines status (home page)](#machines-status-home-page)
- [Users](#users)
- [Machines](#machines)
- [Usage history](#usage-history)
- [Authorizations](#authorizations)
- [Maintenance](#maintenance)
- [Interventions](#interventions)
- [Roles](#roles)
- [Machine types](#machine-types)
- [System page](#system-page)
- [Firmware update of the boards](#firmware-update-of-the-boards)
- [Configuration editor](#configuration-editor)
- [Weekly summary emails](#weekly-summary-emails)
- [Excel export](#excel-export)
- [Use on phones](#use-on-phones)
- [Release notes](#release-notes)
- [Technical details](#technical-details)

# Authentication

The application is reached at `https://HOSTNAME:23336/`. The machines status page is public; every other page requires a login.

![Login page](media/login.png)

Who can log in:

-   The user must have an email address and a password.
-   The role of the user must have the « Can admin backend » flag: these users can open all pages.
-   Users whose role only has the « Authorize all » flag can log in, but they only see the machines status page. The administration pages answer with error 403.
-   Disabled or deleted users cannot log in. If they are logged in when they are disabled, their session ends at the next page.

The two flags at the top right switch the interface language (English or Italian).

## First login

After installation, a default administrator account is created with the email address of the configuration file (`settings.toml`, key `web.default_admin_email`).

-   **Email**: `admin@fablab.org` (or the email configured in `settings.toml`)
-   **Password**: `admin`

**Important**: change the default password immediately after the first login. To do so, use « Forgot your password? » on the login page, or the key button on the Users page.

## Password reset

Click « Forgot your password? » on the login page and enter your email address. You receive an email with a link to choose a new password, of at least 8 characters. The link is valid for 30 minutes and works once. It points to the **Base URL** of the configuration, or to the name of the server when no Base URL is set. This requires working email settings (see [Configuration editor](#configuration-editor)).

![Password reset request](media/forgot_password.png)

An administrator can also send this email to another user with the key button on the Users page.

# Menu

The menu is displayed at the top of all pages. For an administrator it contains: Users, Machines, History, Authorizations, Maintenance, Interventions, Roles, Machine types, System and Logout.

-   Clicking on **FabOMatic** or on **Home** opens the machines status page.
-   A warning « MQTT » appears next to the name when the backend is not connected to the MQTT broker. In this case the boards cannot communicate with the backend.
-   On a narrow screen the menu is folded into a button at the top of the page.

# Machines status (home page)

The home page presents a real-time view of the machines. It updates itself every 30 seconds.

![Machines status](media/dashboard.png)

The first row counts the machines in each status. Each machine then has its own card. A machine has only one status, chosen in this order:

-   **IN USE** = there is an open use record (manual or automatic) on this machine
-   **BLOCKED** = the machine has been flagged « Blocked »
-   **MAINTENANCE** = the machine is free but a maintenance is due according to its plan
-   **OFFLINE** = the board has not contacted the backend for more than 90 seconds
-   **FREE** = the machine is idle and waiting for users

The name of the current user and the IP address of the board are shown to logged-in users only. Without login, the page shows the status of each machine and nothing else:

![Machines status without login](media/dashboard_public.png)

For an administrator, the name of a machine is a link to its usage history.

# Users

Users are identified by the ID of their RFID card. There is no strong authentication of RFID cards on the board, only the chip ID is read. This is a limitation of the MFRC522 reader used by the Fab-O-Matic PCB.

## View

![Users list](media/users_list.png)

The list can be searched by name, surname, email or card ID, and filtered by role and status. The buttons on each row are:

-   **Edit** (pencil): change the user.
-   **Delete** (bin): after a confirmation, the user is removed from the list, cannot use the machines and cannot log in. The past uses of the user are kept.
-   **Reset password** (key): after a confirmation, sends the password reset email to the user. The button is shown only for users with an email address.

The second table lists the last 20 RFID cards which were rejected by a board because they are unknown. « Convert to new user » opens the Add User page with the card ID already filled in. This simplifies the initial registration of the FabLab members. Once the user is created, the rejected card records of this card are removed.

## Add or edit a user

This page is reached with the « Add User » button, the « Convert to new user » button or the Edit button.

![Add user](media/users_add.png)

-   **Name** and **Surname**
-   **Role**: see [Roles](#roles)
-   **Card UUID**: 8 hexadecimal characters, or empty. The UUID is displayed on the LCD of the board when an unknown card is tapped.
-   **Email**: required for backend administrators, for the password reset and for the weekly summary emails
-   **User is disabled**: a disabled user cannot use the machines and cannot log in
-   **Receive weekly summary emails**: see [Weekly summary emails](#weekly-summary-emails)

# Machines

Every machine has a unique ID. A Fab-O-Matic board is linked to a machine by this ID.

## View machines

![Machines list](media/machines_list.png)

The list can be searched by name or type, and filtered by status and maintenance.

-   **Usage**: cumulated hours of use by the users. It is not reset by maintenance.
-   **Status**: Active or Blocked.
-   **Maintenance**: the maintenance plan of the machine. For each maintenance the list shows the hours of use since the last intervention and the period. The label is OK or EXPIRED.
-   **Last seen**: when a board last transmitted the status of the machine.
-   **Remote**: the green button starts the machine remotely and the red button stops it, after a confirmation. This is for cloud-enabled machines such as BambuLab printers. The machine must be online and your own user must have a card UUID, because the use is recorded under your name.
-   **Actions**: view the usage history of the machine, edit the machine, delete the machine.

## Add or edit a machine

![Add machine](media/machines_add.png)

-   **Machine Name**: the board reads the name from the backend and updates it within a minute.
-   **Machine Type**: see [Machine types](#machine-types)
-   **Machine Hours**: cumulated hours of use, as a decimal number (1.5 for 1 hour 30 minutes)
-   **Blocked**: nobody can use a blocked machine, except users whose role has the « Authorize all » flag.

## Machine history

The chart button opens the most recent uses of one machine (up to 500 records), with an Excel export.

![Machine history](media/machines_history.png)

# Usage history

## View

This page shows the latest uses of all machines (up to 500 records). Use the filters by user, machine and start time to find older records.

![Usage history](media/uses_list.png)

-   The rows of the machines currently in use are highlighted and show « Still in use ».
-   A clock icon next to the start time means that the board recorded the use while it was offline and sent it later.
-   « Delete » removes a use record after a confirmation.

## Manual registration

This registers a use of a machine by a user, for example to track machine hours when the board was not working.

![Manual registration](media/uses_add.png)

# Authorizations

Authorizations map users to machines. They are ignored in two cases: the role of the user has the « Authorize all » flag, or the type of the machine does not require an authorization (see [Machine types](#machine-types)).

## View authorizations

The list can be filtered by machine and by user.

![Authorizations list](media/authorizations_list.png)

-   **Add Authorization**: adds one user on one machine
-   **Add in bulk**: adds many users on one machine
-   **Edit** and **Delete** on each row

## Add authorization

![Add authorization](media/authorizations_add.png)

## Add in bulk

Select the machine, then check the users or click « Add All users... ». Only the checked users are added. Users who are not checked keep their current authorizations. To remove an authorization, use the Delete button of the list.

![Bulk add authorizations](media/authorizations_bulkadd.png)

# Maintenance

A maintenance is a regular operation which is due every X hours of use of a machine.

## View

The list can be filtered by machine and by description.

![Maintenance list](media/maintenances_list.png)

## Add or edit a maintenance

![Add maintenance](media/maintenances_add.png)

-   **Description of maintenance**: what needs to be done
-   **LCD Message**: the text displayed on the LCD of the board when the maintenance is due
-   **Number of use hours to trigger**: hours of use between two interventions, as a decimal number
-   **Instructions URL**: optional link to instructions, for example from the manufacturer
-   **Machine to maintain**

# Interventions

An intervention records that a maintenance was performed, by whom and when.

## View

![Interventions list](media/interventions_list.png)

The list shows up to 500 records and can be filtered by machine and by user.

## Register manually

Interventions are created automatically when a maintainer taps the card on the board of the machine. They can be added manually if the maintenance was done while the board was offline.

![Add intervention](media/interventions_add.png)

# Roles

Roles configure the privilege levels of the users.

## View

![Roles list](media/roles_list.png)

-   **Authorize all**: the user can use any machine in any state, also blocked machines. Authorizations are ignored. This can be useful in an initial phase where all FabLab users may use all machines.
-   **Maintainer** (« Can perform maintenance »): the user can perform a maintenance by tapping the card on the board.
-   **Backend admin** (« Can admin backend »): the user can log in to this web interface with an email address. For the first access, an administrator sends the password email with the key button on the Users page.
-   **Reserved**: roles which cannot be deleted.

The Anonymous role is used for anonymized users, to limit the retention of personal data in the system.

## Add or edit a role

![Add role](media/roles_add.png)

# Machine types

## View

![Machine types list](media/machine_types_list.png)

-   **Auto-logoff**: if a user remains logged on a machine longer than this delay in minutes, the board logs the user off. With 0 there is no automatic logoff.
-   **Power-off**: when the user logs off, the machine is powered off after this grace period in minutes. With 0 the machine is powered off immediately. This reduces the power cycles of the equipment.
-   **Access control**: either the users need an authorization for the machines of this type, or no authorization is required.

## Add or edit a machine type

![Add machine type](media/machine_types_add.png)

# System page

This page gives an overview of the host server, maintenance functions, and the list of the boards which announced themselves on the MQTT broker.

![System page](media/system_info.png)

Database info

-   **Download DB**: downloads the SQLite database, for backups.
-   **Restore database**: uploads a database file which replaces the current one. The file must have the `.sqldb` extension and be a database of this application, of this version or an older one: any other file is refused and the current database is kept. The previous database is kept beside it with the `.bak` extension.

System info

-   **MQTT Status**: Connected or Disconnected
-   **Machine info**, **Disk free**, **RAM free**: information about the host (in this example, a Raspberry Pi)
-   **Download Logs**: downloads the application log file
-   **Reboot system**: reboots the host, after a confirmation

Application info

-   **Version installed** and **Version available**: the latest version is read from the PyPI repository. Without internet access it is shown as « unknown (offline) ».
-   **Edit Configuration**: opens the [Configuration editor](#configuration-editor)
-   **Update application (pip)**: runs `pip install --upgrade` and restarts the application, after a confirmation
-   **Restart application**: restarts the `FabOMatic` systemd service, after a confirmation

Boards list

-   **Serial number**: the serial number of the board
-   **Machine**: the machine ID which the board announces
-   **IP address**: the IP address of the board
-   **FW Version**: the git version of the firmware announced by the board
-   **Free heap**: the free memory announced by the board
-   **Last seen**: when the board last announced itself. Announcements are independent of the other messages of the board.
-   **Firmware update**: opens the [Firmware update of the boards](#firmware-update-of-the-boards)

Boards to configure

This list appears above the boards list only when a board needs attention:

-   a board which has not been given a machine yet (« No machine »). A new board, or a board after a factory reset, keeps its machine locked for everybody and shows « Not configured » with its serial number on its display;
-   a board which announces a machine unknown to the backend (« Unknown machine »), for example a machine which was deleted;
-   two boards which announce the same machine (« Claimed by several boards »): one of them was given the wrong machine.

To give a machine to a board, find its serial number in the list, choose the machine in **Assign to machine** and press « Assign ». The board saves the machine in its own memory and restarts: within a minute it leaves this list and appears in the boards list under its machine. The board must be switched on and online at that moment. A machine which already has a board online cannot be given to another board: switch the other board off, or give it another machine first.

A board which already has a machine can be moved to another one in the same way, from the **Assign to machine** column of the boards list. The column shows « Offline » for a board which has not announced itself in the last minutes: a board announces itself every two minutes, so a board which has just been switched on can take that long to be offered.

The machine is saved in the board, not in the firmware image: it is kept across firmware updates, and the board keeps working with it when the backend is offline. The machine can also be entered in the **Machine ID** field of the WiFi configuration portal of the board.

# Firmware update of the boards

This page loads a new firmware image on the boards over the network (OTA), without connecting a cable to each board. Open it with the « Firmware update » button under the boards list of the System page.

To update boards:

1.  Choose the **Firmware image**: the `firmware.bin` file built by PlatformIO for the hardware of the boards (`.pio/build/<environment>/firmware.bin`).
2.  Enter the **OTA password**: the `ota_password` compiled in the firmware which is running on the boards (`conf/secrets.hpp`). Leave it empty to use the password saved in the [Configuration editor](#configuration-editor).
3.  Tick the boards to update, then press « Update selected boards » and confirm.

The boards are updated one after the other; each upload takes one to two minutes. The last column shows the progress, then « Loaded, the board restarts » or « Failed » with the reason, for example a wrong OTA password. The page can be closed during the update: the result of the last update stays displayed until the application restarts. After the upload the board restarts by itself, and its new version appears in the **FW Version** column when it announces itself again. The last column then tells what the board did: « Updated, the board is back online » when it announced itself again under the same machine, « The board came back without machine » or « as another machine » when the new firmware does not hold the same machine (assign it again from the System page), or « The board did not come back online after the update » after five minutes of silence: check the board on site.

Safeguards:

-   Only boards which are online can be selected, and only when their machine is not in use: the board does not supervise the machine during the upload.
-   The image must be the same firmware build (hardware and language, for example `hardware-rev0-it_IT`) as the one running on the board. To change build, or to update a board with an old firmware which does not announce its build, tick « Load the image even if it is a different build... ». An image built for other hardware can make the board unusable until it is flashed again with a cable.
-   A board refuses an image which was damaged during the transfer, and keeps running its current firmware.

The backend must be reachable from the boards: during the update each board opens a TCP connection to the backend host. Allow incoming connections from the boards if the host runs a firewall.

# Configuration editor

The configuration editor changes the settings of FabOMatic from the web interface, without SSH access or manual file editing. Open it with the « Edit Configuration » button of the System page.

![Configuration editor](media/settings.png)

## Configuration file locations

FabOMatic searches for the configuration file in this order:

1.  `~/.config/FabOMatic/settings.toml` (recommended: specific to the user, kept by pip upgrades)
2.  `/etc/FabOMatic/settings.toml` (system-wide, requires root access)
3.  `~/FabOMatic/settings.toml` (alternative user location)
4.  The package directory (backward compatibility only)

The path of the active file is displayed at the top of the editor. When no file exists, one is created from the example in `~/.config/FabOMatic/`.

## Settings

Database Settings

-   **Database URL**: connection string of the database, for example `sqlite:///database.sqldb`
-   **Database Name**: logical name of the database

MQTT Settings

-   **MQTT Broker**: hostname or IP address of the MQTT broker (for example `localhost`)
-   **MQTT Port**: port of the broker (default `1883`)
-   **Client ID**: unique identifier of this backend on the broker
-   **Machine Topic**: base topic of the machines (for example `machine`)
-   **Reply Subtopic**: subtopic for the replies of the backend to the boards (for example `/reply`)
-   **Stats Topic**: topic where the backend publishes its statistics (for example `stats`)
-   **MQTT User**: username on the broker, empty if not used

Web Application Settings

-   **Secret Key**: key which signs the sessions and the password reset links. A random key is created at the first start. It is never displayed: leave it empty to keep the current one. A new key logs every user out.
-   **Default Admin Email**: email of the default administrator, used for the first login and when the database is created
-   **Base URL**: external address of the application, used for the links in emails (password reset, weekly summary), for example `fabpi.local:23336`. When empty, the name of the server is used

Email Settings

-   **SMTP Server** and **SMTP Port** (typically `587` with TLS)
-   **Use TLS**
-   **Username** and **Password**: the password is never displayed, leave it empty to keep the current one
-   **Sender Email**: address used as sender of the emails

Weekly Summary Settings

-   **Enable weekly summary emails**
-   **Email Language**: English or Italian

Firmware update Settings

-   **OTA password**: the password compiled in the firmware of the boards, used by the [Firmware update of the boards](#firmware-update-of-the-boards). It is never displayed: leave it empty to keep the current one
-   **OTA port**: port of the update service of the boards (default `3232`)

## Saving changes

1.  Change the settings in the form.
2.  Click « Save Configuration ». The settings are checked, the previous file is kept with the `.bak` extension, and the new file is written.
3.  Click « Restart Application ». The changes take effect only after a restart.

Notes:

-   Invalid entries are rejected with an error message and nothing is saved.
-   The email password is stored in plain text in the configuration file. Restrict the permissions of this file.

# Weekly summary emails

FabOMatic can send a weekly activity summary by email. The email contains:

-   the time spent on each machine during the past week
-   the machines with a maintenance due
-   the RFID cards which were rejected because they are unknown

To use this function:

1.  Fill in the email settings and the Base URL in the [Configuration editor](#configuration-editor), and enable the weekly summary.
2.  For each recipient, enter an email address and check « Receive weekly summary emails » on the user page.
3.  Schedule the command `python -m FabOMatic --weekly-summary` once a week, for example with cron.

# Excel export

Most lists have an « Export to Excel » or « Export table » button below the table. It exports the underlying database tables as an Excel file. Passwords are not exported.

# Use on phones

The interface adapts to phones and tablets. The menu is folded into a button, the machine cards are stacked and wide tables scroll horizontally.

![Machines status on a phone](media/dashboard_mobile.png)

# Release notes

## 1.2.0 (December 2026)

Security release: fixes of the audit of December 2026.

-   Every installation has its own secret key, created at the first start. If the settings still held the published key, everybody has to log in again after the update.
-   The links sent by email (password reset, weekly summary) use the address set in `web.base_url` of `settings.toml`, by default the host name. Set it when the backend is reached through another name. A password reset link works once.
-   Forms posted by another site are refused. A page left open during the update answers « This form has expired »: reload it.
-   A database to restore is checked before it replaces the database in use.
-   The settings page no longer shows the secret key and the passwords (an empty field keeps the value), and exports no longer hold the password hashes.
-   One user per email address and per card. A logged-in administrator cannot delete, disable or demote itself.
-   A machine type which still has machines cannot be deleted.
-   The backend keeps running when a machine is deleted while its board is on, or when a round of its main loop fails.

## 1.1.3 (December 2026)

-   A machine can be given to any online board from the boards list of the System page, also to a board which already has one.
-   A board stays online between two of its announces: it was shown offline, and could not be given a machine, part of the time.

## 1.1.2 (December 2026)

-   First configuration of the boards from the System page: boards without a machine, with an unknown machine or claiming the same machine are listed, and a machine is given to a board by its serial number.

## 1.1.1 (December 2026)

-   Firmware update of the boards from the web interface (OTA).

## 1.1.0 (December 2026)

-   **Python 3.12 or later is required.**
-   The interface is usable on phones: new login page, responsive tables, folding menu.
-   A confirmation is asked before reboot, update, restart, and remote start or stop of a machine.
-   The Italian translation is complete.
-   The public machines status page no longer shows user names and board IP addresses.
-   Fixed: deleted or disabled users could still log in.
-   Fixed: machine hours were counted twice when a board sent a use again.
-   Fixed: a malformed MQTT message could stop the reception of all messages.
-   Fixed: the database restore accepted files of any type.
-   Fixed: the server stopped answering after many page loads.
-   Fixed: several pages returned an error.
-   Updated libraries: Bootstrap 5.3.9, paho-mqtt 2.2, SQLAlchemy 2.1.

## 1.0.6 and 1.0.7 (September 2026)

-   Security: every administration page now requires a role with the « Can admin backend » flag. Users with only « Authorize all » see the machines status page only.
-   Security: debug mode disabled, a leaked credential removed from the repository.
-   1.0.7 fixed an error on every administration page introduced by 1.0.6.

## 1.0.1 (October 2025)

-   Weekly summary emails.
-   « Receive weekly summary emails » checkbox on the user page.
-   Fixed: links in emails were displayed as text.

## 1.0.0 (October 2025)

-   New interface: new colors, icons, breadcrumbs, highlighted current page.
-   Search and filters on the lists.
-   Machines status page with counters per status and automatic refresh.
-   Emails are sent in the background with a timeout, so a mail server problem no longer blocks the interface.
-   Fixed: the counter of free machines could be negative.

## 0.7.3 and 0.7.4 (2024)

-   Configuration editor in the System page.
-   Fixed: the application could hang while sending an email.

# Technical details

-   <https://github.com/fablab-bergamo/rfid-backend>
-   Python 3.12 Flask application with an MQTT client and a SQLite database
