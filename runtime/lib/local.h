/* Storage that belongs to one instance. On bare several instances share one
 * kernel image, one per CPU, and the build defines this as _Thread_local
 * (local-exec, under %fs); everywhere else it is an ordinary static. */
#ifndef AMAE_LOCAL_H
#define AMAE_LOCAL_H
#ifndef AMAE_INSTANCE_LOCAL
#define AMAE_INSTANCE_LOCAL
#endif
#endif
