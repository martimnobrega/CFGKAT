#define IS_ERR(x) ((x) == 0)
#define PTR_ERR(x) -1

#define list_for_each(pos, head) \
    for (pos = head; pos != 0; pos = pos->next)

#define CLEANUP_AND_EXIT(err_code) do { \
    cleanup_step_1(); \
    cleanup_step_2(); \
    ret = (err_code); \
    goto out; \
} while (0)

typedef struct Node {
    struct Node *next;
} Node;

int process_data(Node *head) {
    int ret = 0;
    Node *curr;

    if (IS_ERR(head)) {
        CLEANUP_AND_EXIT(-22);
    }

    list_for_each(curr, head) {
        ret++;
    }

out:
    return ret;
}