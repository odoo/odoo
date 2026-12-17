%global name odoo
%{!?release: %global release 1}
%global unmangled_version %{version}
%global __requires_exclude ^/usr/bin/python2$

Summary: Odoo Server
Name: %{name}
Version: %{version}
Release: %{release}
Source0: %{name}-%{unmangled_version}.tar.gz
License: LGPL-3
Group: Development/Libraries
BuildRoot: %{_tmppath}/%{name}-%{version}-%{release}-buildroot
Prefix: %{_prefix}
BuildArch: noarch
Vendor: Odoo S.A. <info@odoo.com>
Requires: dejavu-sans-fonts
Requires: postgresql
Requires: python3-freezegun
# reportlab 4 has no usable renderPM backend in Fedora 38, needed to render barcodes
Requires: python3-reportlab < 4
BuildRequires: python3-devel
BuildRequires: pyproject-rpm-macros
BuildRequires: systemd-rpm-macros
Requires(pre): shadow-utils
Recommends: logrotate
Recommends: postgresql-contrib
Recommends: postgresql-server
Recommends: python3-ldap
%{?systemd_ordering}
Url: https://www.odoo.com

%description
Odoo is a complete ERP and CRM. The main features are accounting (analytic
and financial), stock management, sales and purchases management, tasks
automation, marketing campaigns, help desk, POS, etc. Technical features include
a distributed server, an object database, a dynamic GUI,
customizable reports, and XML-RPC interfaces.

%generate_buildrequires
%pyproject_buildrequires

%prep
%autosetup

%build
%py3_build

%install
%py3_install
install -D -p -m 0644 debian/odoo.service %{buildroot}%{_unitdir}/odoo.service
install -D -p -m 0644 debian/logrotate %{buildroot}%{_sysconfdir}/logrotate.d/odoo
install -d %{buildroot}%{_sysconfdir}/odoo %{buildroot}%{_sharedstatedir}/odoo %{buildroot}%{_localstatedir}/log/odoo
cat > %{buildroot}%{_sysconfdir}/odoo/odoo.conf << EOF
[options]
; This is the password that allows database operations:
; admin_passwd = admin
db_host = False
db_port = False
db_user = odoo
db_password = False
addons_path = %{python3_sitelib}/odoo/addons
default_productivity_apps = True

EOF

%pre
getent group odoo > /dev/null || groupadd --system odoo
getent passwd odoo > /dev/null || useradd --system --no-create-home --shell /sbin/nologin -g odoo odoo

%post
# Register odoo as a postgres user with "Create DB" role attribute
su - postgres -c "createuser -d -R -S odoo" 2> /dev/null || true
%systemd_post odoo.service

%preun
%systemd_preun odoo.service

%postun
%systemd_postun_with_restart odoo.service

%files
%license LICENSE COPYRIGHT
%doc README.md
%{_bindir}/odoo
%{python3_sitelib}/%{name}-*.egg-info
%{python3_sitelib}/%{name}
%{_unitdir}/odoo.service
%dir %{_sysconfdir}/odoo
%config(noreplace) %attr(0640, odoo, odoo) %{_sysconfdir}/odoo/odoo.conf
%config(noreplace) %{_sysconfdir}/logrotate.d/odoo
%dir %attr(0750, odoo, odoo) %{_sharedstatedir}/odoo
%dir %attr(0750, odoo, odoo) %{_localstatedir}/log/odoo
