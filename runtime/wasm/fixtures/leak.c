/* Companion of leak.s: the call of amae_step that leaks, the second. */
int amae_fixture_leak_now(void);

int amae_fixture_leak_now(void) {
    static int calls;
    return ++calls == 2;
}
