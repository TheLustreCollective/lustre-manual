+++
title = "Persistent Client Cache (PCC)"
weight = 16
+++

This chapter describes Persistent Client Cache (PCC).

## Introduction {#pcc-intro}

Flash-based SSDs help to (partly) close the ever-increasing performance gap between magnetic disks and CPUs. SSDs build a new level in the storage hierarchy, both in terms of price and performance. The large size of data sets stored in Lustre, ranging up to hundreds of PiB in the largest centers, makes it more cost-effective to store most of the data on HDDs and only an active subset of data on SSDs.

The PCC mechanism allows clients equipped with internal SSDs to reduce network and server load for repetitive read-intensive workloads without losing the benefits of the global Lustre namespace. PCC caches copies of Lustre files that are not modified on the local storage of one or many clients, and uses the Lustre layout lock to keep the cached copies consistent with the global filesystem state.

The main advantage of using this cache on the Lustre clients is that the I/O stack is much simpler for the cached data, as there is no interference with I/Os from other clients, which enables performance optimizations. There are no special requirements on the hardware of the client nodes. Any Linux filesystem, such as ext4 on an NVMe device, can be used as a PCC cache. Local file caching reduces the pressure on the object storage targets (OSTs), as files that are read repeatedly are read from the local cache instead of the OSTs.

## Design {#pcc-design}

PCC implements read-only caching (PCC-RO) of Lustre files on the local storage of the clients. It is intended for files that are not modified, but are read repeatedly by one or many clients. The same file can be cached by many clients at the same time.

Each client has a group of local caches, called PCC backends. A file must be attached to a PCC backend before it can be read from the cache. The file can be attached explicitly with the `lfs pcc attach` command, or automatically when it is opened read-only and it matches the rule of a PCC backend, see [Rule-based Persistent Client Cache](@/03-administration/persistent-client-cache.md#pcc-design-rules). When a file is attached, the client sets the `LCM_FL_PCC_RDONLY` flag in the file layout on the MDT, adds a PCC-RO component to the layout, and copies the file data from the OSTs into the cache. While the flag is set, reads of the file on that client are served from the cached copy, and the client holds the layout lock of the file. PCC caches entire files.

Any write to the file, or a truncate, clears the `LCM_FL_PCC_RDONLY` flag on the MDT. This revokes the layout lock from all clients, which detaches the file from all of their caches, so that no client reads stale data. The file can be cached again after it is attached again. The cached file is only a copy of the Lustre file, so if a read from the cache fails, or the attach fails, the client reads the data from the OSTs instead. A cached copy can also be detached manually with the `lfs pcc detach` command, or when the layout lock is cancelled by the client, for example to shrink its lock LRU. A detached copy that is still valid can be attached again automatically without copying the data, see `auto_attach` in [Add a PCC backend on a client](@/03-administration/persistent-client-cache.md#pcc-operations-add).

PCC needs Lustre 2.16 or later on both the client and the MDS. It does not use the Lustre HSM mechanism, so no HSM coordinator or copytool is needed. Clients of Lustre 2.14 and later that do not support PCC ignore the PCC-RO component in the layout of a file, and read the file from the OSTs. The `lfs pcc delete` command removes this component, see [Delete the PCC component of given files](@/03-administration/persistent-client-cache.md#pcc-operations-delete).

In Lustre 2.17 and later, files encrypted with fscrypt can be cached. An encrypted file is only attached to the cache when its encryption key is loaded on the client. The cached copy holds the encrypted data of the file, which is only decrypted in the client page cache with the correct key.

### Rule-based Persistent Client Cache {#pcc-design-rules}

PCC includes a rule-based, configurable caching infrastructure that enables it to achieve various objectives, such as customizing I/O caching and providing performance isolation and QoS guarantees. Each PCC backend has exactly one rule, which is given when the backend is added with `lctl pcc add`. To change the rule, the PCC backend must be deleted and added again with the new rule.

The rule is checked when a regular file that is not cached yet is opened. The file is attached to the cache automatically if all of the following conditions are true:

- the file is opened with `O_RDONLY`;
- the file matches the rule of the PCC backend. The rule is matched against the user and group ID of the process that opens the file, the project ID, name, size and modification time of the file;
- the file passes the permission check of the `llite.*.pcc_mode` parameter, see [PCC Client Tunables](@/03-administration/persistent-client-cache.md#pcc-tunables).

See [Add a PCC backend on a client](@/03-administration/persistent-client-cache.md#pcc-operations-add) for the syntax of the rules.

## PCC Command Line Tools {#pcc-operations}

Lustre provides `lfs` and `lctl` command line tools for users to interact with the PCC feature.

### Add a PCC backend on a client {#pcc-operations-add}

*Command:*

```console
client# lctl pcc add mountpoint pccpath --param|-p cfgparam
```

The above command will add a PCC backend to the Lustre client.

{% <table widths="33,67"> %}

| Option | Description |
| --- | --- |
| *mountpoint* | The Lustre client mount point. When a client node has more than one Lustre mount point or Lustre filesystem instance, only the PCC backend of the specified mount point is configured. |
| *pccpath* | The directory path on the local filesystem for the PCC cache. It must be an absolute path. The whole filesystem does not need to be dedicated exclusively to the PCC cache, but the directory should not be accessible to regular users. |
| `--param\|-p` *cfgparam* | A string that holds the caching rule of the PCC backend, followed by name-value pairs that configure it, such as the attach ID. This option is required. |

{% </table> %}

The MDS must support PCC-RO, or adding a PCC backend fails with `EOPNOTSUPP`.

In Lustre 2.18 and later, `lctl pcc add` also passes the full path of *mountpoint* to the client, which is needed to copy large files into the cache with direct I/O, see [PCC Client Tunables](@/03-administration/persistent-client-cache.md#pcc-tunables).

*Caching rule:*

The *cfgparam* string starts with the caching rule, which is mandatory. A rule is made of expressions in the form `*field*={*value * ...}`. Several values of an expression are separated by spaces, and the expression matches if any of them matches. Expressions are combined with `&` as the logical AND operator, and with `,` as the logical OR operator. AND takes precedence over OR. For example, the following command adds a PCC backend on a client:

```console
client# lctl pcc add /mnt/lustre /mnt/pcc --param "projid={500 1000}&fname={*.h5},uid={1001} roid=2"
```

This rule means that files are only cached automatically if either of the following conditions is true:

- the project ID is either 500 or 1000, and the file name ends with "`.h5`";
- the user ID is 1001.

Files that do not match the rule can still be attached with the `lfs pcc attach` command. The following fields are supported in rules:

{% <table widths="33,67"> %}

| Field | Description |
| --- | --- |
| `uid`, `gid` | The numeric user or group ID of the process that opens the file. |
| `projid` | The numeric project ID of the file. |
| `fname`, `filename` | The name of the file, which may contain `*` wildcards, for example `fname={*.h5 *.dat}`. Only the `=` operator can be used. |
| `size` | The size of the file. The value may have a unit suffix such as `K`, `M`, `G` or `T`, and is in MiB if no suffix is given. |
| `mtime` | The time since the file was last modified, that is, the age of the file data. The value is in seconds, or may have one of the unit suffixes `s` (seconds), `m` (minutes), `h` (hours), `d` (days), `w` (weeks) or `y` (years). Only the `<` and `>` operators can be used, for example `mtime>{1h}` matches files that were not modified in the last hour. |

{% </table> %}

Besides the equal (`=`) operator, rule expressions support the greater than (`>`) and less than (`<`) comparison operators, with a single value. For example, files whose size is too large for the cache can be excluded from caching, and a range of user, group or project IDs can be given in a rule. The following rule expressions are all valid:

- ```console
  projid={100}&size>{1M}&size<{500G}
  ```
- ```console
  projid>{100}&projid<{110}
  ```
- ```console
  uid<{1500}&uid>{1000}
  ```
- ```console
  fname={*.h5}&mtime>{1d}
  ```

*Configuration parameters:*

The rule is followed by name-value pairs, separated by spaces, which configure the PCC backend. The boolean parameters accept `1` or `0`. The following parameters are supported:

{% <table widths="33,67"> %}

| Parameter | Description |
| --- | --- |
| `roid` | The attach ID, which selects this PCC backend. It must be given with a non-zero value, and must be unique on this client, but not across the cluster, so different clients can use the same attach ID. |
| `auto_attach` | `auto_attach=1` enables automatic attach of files whose cached copy is still valid, but which were detached, for example by the `lfs pcc detach -k` command or by the revocation of the layout lock (e.g. LRU lock shrinking). Such a file is attached again when it is opened, when its attributes are read, or during I/O, without copying the data again. This is the default. `auto_attach=0` disables automatic attach. It is the same as setting all of `open_attach`, `stat_attach` and `io_attach`. |
| `open_attach`, `stat_attach`, `io_attach` | Enable or disable automatic attach only when the file is opened, when its attributes are read (e.g. by `stat()`), or during I/O, respectively. They are enabled by default. |
| `hsmtool` | The layout of the files in the PCC backend, either `posix_v1` or `posix_v2`. The default is `posix_v2`. |
| `proj_quota` | `proj_quota=1` sets the project ID of the cached copy to the project ID of the Lustre file, so that project quotas on the cache filesystem can limit the cache space used by each project. This is the default. If the cache filesystem does not support project IDs, it is disabled automatically. |
| `mmap_conv` | `mmap_conv=1` moves the page cache pages of a memory-mapped cached file to the Lustre file when the file is detached, instead of dropping them. It is disabled by default, and is ignored with a warning if the client kernel does not support it. |

{% </table> %}

The *pccpath* of each PCC backend must also be unique on the client.

### Delete a PCC backend from a client {#pcc-operations-del}

*Command:*

```console
client# lctl pcc del [options] mountpoint pccpath
```

The above command will delete a PCC backend from a Lustre client.

{% <table widths="33,67"> %}

| Option | Description |
| --- | --- |
| *mountpoint* | The Lustre client mount point. |
| *pccpath* | The path of the PCC backend, as given to `lctl pcc add`. |
| `--keep-data\|-k` | By default, when removing a PCC backend from a client, the PCC backend filesystem is scanned and all of the cached copies found there are detached and removed (uncached). This option only removes the PCC backend from the client, and keeps the cached copies. |
| `--verbose\|-v` | Print the cached copies as they are detached and removed. |
| `--abort\|-a` | Abort the attach of the files that are being attached to the PCC backend, and remove their partial cached copies. With `--keep-data`, the cached files stay attached, and only the attaches in progress are aborted. |
| `--wait\|-w` | Wait for the files that are being attached to finish copying before they are detached, and before the PCC backend is removed. With `--abort`, wait for each aborted attach to finish. Without this option, files that are being attached are skipped, and the PCC backend filesystem may still be in use, and fail to unmount, until their attach finishes. |
| `--keep-conf\|-C` | Keep the PCC backend configured on the client, and only clean up its cache, for example to remove all cached copies, or with `--rmdir`. |
| `--rmdir\|-R` | Remove the empty directories in the PCC backend that are left by the removed cached copies. The top directory of the PCC backend is kept. With `--keep-conf` and `--keep-data`, only the empty directories are removed. |

{% </table> %}

*Examples:*

The following command will delete the PCC backend `/mnt/pcc` on a client with the mount point `/mnt/lustre`, and remove its cached copies:

```console
client# lctl pcc del /mnt/lustre /mnt/pcc
```

The following command will delete the PCC backend `/mnt/pcc` on a client with the mount point `/mnt/lustre`, but keep the cached copies in the PCC backend:

```console
client# lctl pcc del -k /mnt/lustre /mnt/pcc
```

The following command will remove all cached copies and empty directories from the PCC backend `/mnt/pcc`, waiting for attaches in progress, and keep the PCC backend configured:

```console
client# lctl pcc del -C -R -w /mnt/lustre /mnt/pcc
```

### Remove all PCC backends on a client {#pcc-operations-clear}

*Command:*

```console
client# lctl pcc clear [options] mountpoint
```

The above command will remove all PCC backends on a Lustre client. It accepts the same options as `lctl pcc del`, see [Delete a PCC backend from a client](@/03-administration/persistent-client-cache.md#pcc-operations-del).

*Examples:*

The following command will remove all PCC backends from a client with the mount point `/mnt/lustre`:

```console
client# lctl pcc clear /mnt/lustre
```

The following command will remove all PCC backends from a client with the mount point `/mnt/lustre`, but keep the cached copies in the PCC backends:

```console
client# lctl pcc clear -k /mnt/lustre
```

### Abort the attaches in progress on a client {#pcc-operations-abort}

*Command:*

```console
client# lctl pcc abort [--detach|-d] [--verbose|-v] [--wait|-w] mountpoint [pccpath]
```

In Lustre 2.18 and later, the above command aborts the attach of the files that are being attached to the PCC backend *pccpath*, or to all PCC backends of the client if *pccpath* is not given, and removes their partial cached copies. The PCC backends are not removed, and the files already in the cache stay attached, unless `--detach` is given. An attach that has not created its cached copy yet when the PCC backend is scanned is not aborted.

{% <table widths="33,67"> %}

| Option | Description |
| --- | --- |
| `--detach\|-d` | Also detach the files already in the cache, but keep their cached copies, so that they can be attached again without copying the data. |
| `--verbose\|-v` | Print the files as their attach is aborted, and as they are detached. |
| `--wait\|-w` | Wait for each aborted attach to finish. As the PCC backend stays configured, new attaches may still start. Use `lctl pcc del` to stop using a PCC backend. |

{% </table> %}

*Examples:*

The following command aborts the attaches to all PCC backends of the client mounted at `/mnt/lustre`, and waits for them to finish:

```console
client# lctl pcc abort -w /mnt/lustre
```

### List all PCC backends on a client {#pcc-operations-list}

*Command:*

```console
client# lctl pcc list mountpoint
```

The above command will list all PCC backends on a Lustre client, with their rules and configuration parameters.

*Examples:*

The following command will list all PCC backends on a client with the mount point `/mnt/lustre`:

```console
client# lctl pcc list /mnt/lustre
```

### Attach given files into PCC {#pcc-operations-attach}

*Commands:*

```console
client# lfs pcc attach [options] file ...
client# lfs pcc attach_fid [options] --mnt|-m mountpoint fid ...
```

The above commands will attach the given files, or the files with the given FIDs, to PCC and copy their data into the cache.

{% <table widths="33,67"> %}

| Option | Description |
| --- | --- |
| `--id\|-i` *ID* | The attach ID (`roid`) that selects the PCC backend to use. If it is not given, the first PCC backend on the client is used. |
| `--mnt\|-m` *mountpoint* | The Lustre client mount point, for `attach_fid`. |
| `--async\|-A` | Return without waiting for the file data to be copied into the cache. The data is copied by a background thread, and reads go to the OSTs until the copy is finished. Use `lfs pcc state` to see if the file is still being attached. If the copy fails, the file is not attached. |
| `--pin\|-p` | Pin the file for the PCC backend before it is attached, as `lfs pcc pin` does, see [Pin or unpin given files in PCC](@/03-administration/persistent-client-cache.md#pcc-operations-pin). If the file cannot be pinned, it is not attached. If the attach fails, the file stays pinned. |

{% </table> %}

In Lustre 2.18 and later, files of at least `llite.*.pcc_dio_attach_threshold` bytes are copied into the cache with direct I/O by the `ll_fid_path_copy` helper, see [PCC Client Tunables](@/03-administration/persistent-client-cache.md#pcc-tunables).

*Examples:*

The following command will attach the file `/mnt/lustre/test` to the PCC backend with the attach ID 2:

```console
client# lfs pcc attach -i 2 /mnt/lustre/test
```

The following command will attach the file with FID `0x200000401:0x1:0x0` to the first PCC backend of the client:

```console
client# lfs pcc attach_fid -m /mnt/lustre 0x200000401:0x1:0x0
```

The following command will pin the file `/mnt/lustre/rotest` and attach it, copying the data in the background:

```console
client# lfs pcc attach -A -p /mnt/lustre/rotest
```

### Detach given files from PCC {#pcc-operations-detach}

*Commands:*

```console
client# lfs pcc detach [options] file ...
client# lfs pcc detach_fid [options] --mnt|-m mountpoint fid ...
```

The above commands will detach the given files, or the files with the given FIDs, from PCC.

{% <table widths="33,67"> %}

| Option | Description |
| --- | --- |
| `--keep\|-k` | By default, the `detach` command will detach the file from PCC permanently and remove the cached copy after the detach. This option will only detach the file, but keep the cached copy. It allows the detached file to be attached automatically at the next open if the cached copy of the file is still valid. |
| `--mnt\|-m` *mountpoint* | The Lustre client mount point, for `detach_fid`. For compatibility, the mount point may also be given before the FIDs without `-m`. |
| `--abort\|-a` | If the file is being attached, abort the attach, which removes the partial cached copy. With `--wait`, wait for the aborted attach to finish. |
| `--wait\|-w` | If the file is being attached, wait for the attach to finish and then detach it. Otherwise a file that is being attached is not detached. |

{% </table> %}

*Examples:*

The following command will detach the file `/mnt/lustre/test` from PCC permanently and remove its cached copy:

```console
client# lfs pcc detach /mnt/lustre/test
```

The following command will detach the file `/mnt/lustre/test` from PCC, but allow the file to be attached automatically at the next open:

```console
client# lfs pcc detach -k /mnt/lustre/test
```

The following command will detach the file with FID `0x200000401:0x1:0x0` from PCC permanently and remove its cached copy:

```console
client# lfs pcc detach_fid -m /mnt/lustre 0x200000401:0x1:0x0
```

### Display the PCC state for given files {#pcc-operations-state}

*Command:*

```console
client# lfs pcc state file ...
```

The above command will display the PCC state of the given files on the local client. The following fields are printed for each file:

{% <table widths="33,67"> %}

| Field | Description |
| --- | --- |
| `file` | The pathname of the Lustre file. |
| `type` | The PCC attach type of the file: `readonly` if the file is attached, or `none` if it is not. |
| `PCC_file` | The pathname of the cached copy, relative to the root of the cache filesystem. `(unlinked)` is printed after it if the cached copy was removed. |
| `open_count` | The number of open file handles that use the cached copy. |
| `flags` | Additional states of the file. For a file that is not attached, `attaching` is printed if it is being attached. For an attached file, the flags are printed in hexadecimal. <br> In Lustre 2.18 and later, `attaching,aborting` is printed if the attach is being aborted, and `valid` is printed for a detached file whose cached copy is still valid, so that it can be attached again without copying the data. |

{% </table> %}

The `PCC_file`, `open_count` and hexadecimal `flags` fields are only printed for a file that is attached or open.

*Examples:*

The following command will display the PCC state of the file `/mnt/lustre/test`, which is attached to PCC:

```console
client# lfs pcc state /mnt/lustre/test
file: /mnt/lustre/test, type: readonly, PCC_file: /0bd5/0x200000bd1:0x4:0x0, open_count: 0, flags: 0
```

If the file `/mnt/lustre/test` is not cached in PCC, its PCC state is printed as follows:

```console
client# lfs pcc state /mnt/lustre/test
file: /mnt/lustre/test, type: none
```

### Delete the PCC component of given files {#pcc-operations-delete}

*Command:*

```console
client# lfs pcc delete file ...
```

In Lustre 2.17 and later, the above command removes the PCC-RO component from the layout of the given files. This removes the cached copies of the files from all clients, and allows the files to be accessed by older clients that do not support PCC.

### Pin or unpin given files in PCC {#pcc-operations-pin}

*Commands:*

```console
client# lfs pcc pin [--id|-i ID] file ...
client# lfs pcc unpin [--id|-i ID] file ...
```

In Lustre 2.17 and later, the above commands set or clear the PCC pin flag of the given files for the PCC backend with the given attach ID. The pin flag is stored in the `lustre.pin` extended attribute of the file, so it applies to all clients. It tells cache management tools, such as `lpcc_purge`, not to remove the cached copies of the file from that PCC backend. If `--id` is not given, the attach ID of the first PCC backend on the client is used.

By default, only the root user can pin and unpin files. The `mdt.*.enable_pin_gid` parameter on the MDS allows other users to do so: `0` (the default) only allows the root user, `-1` allows all users, and any other value allows the members of the group with that numeric group ID.

```console
mgs# lctl set_param -P mdt.fsname-*.enable_pin_gid=-1
```

*Examples:*

The following command will pin the file `/mnt/lustre/file` for the PCC backend with attach ID 2:

```console
client# lfs pcc pin -i 2 /mnt/lustre/file
```

## PCC Client Tunables {#pcc-tunables}

The following parameters of the Lustre client control PCC. They are set per client mount point with `lctl set_param llite.*fsname*-*.*parameter *=*value*`.

{% <table widths="33,67"> %}

| Parameter | Description |
| --- | --- |
| `pcc_mode` | The permission mask that controls which opens of a file can attach it to PCC automatically, in octal. The mask is applied to the mode of the file: the user bits allow the owner of the file, the group bits allow the members of the file group, and the other bits allow all users. The default `0400` only allows the owner of a file that the owner can read to attach it automatically. For example, `0444` also allows other users that can read the file. |
| `pcc_async_threshold` | The minimum size of a file that is attached to PCC automatically at open by a background thread, so that the open does not wait for the data to be copied, and reads go to the OSTs until the copy is finished. Smaller files are copied before the open returns. The value may have a unit suffix such as `M` or `G`. The default is 256 MiB. |
| `pcc_async_affinity` | By default (`0`), the background attach threads are spread across the NUMA nodes of the client CPU partitions. If set to `1`, the attach thread is not bound to a NUMA node. |
| `pcc_attach_thread_max` | The maximum number of background attach threads on each mount point, between 1 and 16384. The default is 1024. When the limit is reached, a file is attached inside `open()` instead of by a background thread, so the opening process waits for the copy to finish. The limit is advisory and may be exceeded briefly. |
| `pcc_dio_attach_threshold` | Files of at least this size are copied into the cache with direct I/O by the `ll_fid_path_copy` helper when they are attached. Smaller files are copied by the kernel with buffered I/O, which has less overhead for small files. The value may have a unit suffix such as `M` or `G`. The default is 32 MiB. The direct I/O copy is not used for encrypted files, or if the PCC backend was not added with `lctl pcc add`, which gives the client the mount point needed by the helper. If the helper fails, the file is copied with buffered I/O. |
| `pcc_dio_attach_iosize_mb` | The size of each read and write of the direct I/O copy, in MiB, between 1 and 256. The default is 32. Larger I/Os are faster, but use more memory for each copy thread. `0` disables the direct I/O copy. |
| `pcc_dio_attach_threads_per_file` | The number of threads that copy each file in parallel with direct I/O, between 1 and 256. The default is 4. Small files use fewer threads, so that each thread does at least two I/Os. |
| `enable_pcc_ro` | Enables PCC on the client. It is enabled by default. While it is disabled, adding a PCC backend and attaching a file fail with `EOPNOTSUPP`, and files are no longer attached automatically. Files that are already attached stay attached until the client drops them from its cache, and are not attached again. The `mdt.*.enable_pcc_ro` parameter on the MDS (also enabled by default) controls whether the MDT allows clients to attach files to PCC. |

{% </table> %}

In Lustre 2.17 and later, the client `llite.*.stats` file also counts the `pcc_attach`, `pcc_detach` and `pcc_auto_attach` operations, and the `pcc_attach_bytes` copied into the cache. The `pcc_hit_bytes` counter adds the size of a cached file each time the file is opened from the cache.

## PCC Configuration Example {#pcc-examples}

1. Add a PCC backend on each client. Files of project 1000 that are opened read-only by their owner are cached automatically:
   ```console
   client1# lctl pcc add /mnt/lustre /mnt/pcc -p "projid={1000} roid=1"
   client2# lctl pcc add /mnt/lustre /mnt/pcc -p "projid={1000} roid=1"
   ```
2. Attach a file to the cache, read it, and detach it:
   ```console
   client1# echo "QQQQQ" > /mnt/lustre/test

   client2# lfs pcc attach -i 1 /mnt/lustre/test

   client2# cat /mnt/lustre/test
   QQQQQ

   client2# lfs pcc state /mnt/lustre/test
   file: /mnt/lustre/test, type: readonly, PCC_file: /0bd5/0x200000bd1:0x4:0x0, open_count: 0, flags: 0

   client2# lfs pcc detach /mnt/lustre/test
   ```
