+++
title = "Part III: Administering Lustre"
weight = 4
sort_by = "weight"
template = "section.html"
+++

Part III provides information about tools and procedures to use to administer a Lustre file system. You will find information in this section about:

- [Monitoring a Lustre File System](@/03-administration/lustre-monitoring.md)
- [Lustre Maintenance](@/03-administration/lustre-maintenance.md)
- [Managing Lustre Networking (LNet)](@/03-administration/managing-l-net.md)
- [Upgrading a Lustre File System](@/03-administration/upgrading-lustre.md)
- [Backing Up and Restoring a File System](@/03-administration/backup-and-restore.md)
- [Managing File Layout (Striping) and Free Space](@/03-administration/managing-striping-free-space.md)
- [Managing the File System and I/O](@/03-administration/managing-file-system-io.md)
- [Lustre File System Failover and Multiple-Mount Protection](@/03-administration/managing-failover.md)
- [Configuring and Managing Quotas](@/03-administration/configuring-quotas.md)
- [Hierarchical Storage Management (HSM)](@/03-administration/lustre-hsm.md)
- [Mapping UIDs and GIDs with Nodemap](@/03-administration/lustre-nodemap.md)
- [Configuring Shared-Secret Key (SSK) Security](@/03-administration/lustre-shared-secret-key.md)
- [Managing Security in a Lustre File System](@/03-administration/managing-security.md)
- [Lustre ZFS Snapshots](@/03-administration/zfs-snapshots.md)

{% tip() %}
The starting point for administering a Lustre file system is to monitor all logs and
                console logs for system health:

- Monitor logs on all servers and all clients.

- Invest in tools that allow you to condense logs from multiple systems.

- Use the logging resources provided in the Linux distribution.
{% end %}
