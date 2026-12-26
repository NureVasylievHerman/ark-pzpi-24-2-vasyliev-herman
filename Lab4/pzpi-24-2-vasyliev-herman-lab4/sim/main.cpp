#include "tracker.h"
#include <stdio.h>

int main() {
    cell::Tracker tracker;
    tracker.boot(42);
    char line[512], cmd[32], field[32], value[256], json[384];
    long long t, start, end;
    int a, b, c;
    while (fgets(line, sizeof(line), stdin)) {
        if (sscanf(line, "%31s", cmd) != 1) continue;
        if (!strcmp(cmd, "set") && sscanf(line, "%*s %31s %255[^\r\n]",field,value)==2) {
            puts(tracker.config.set(field, value) ? "ok" : "error");
        } else if (!strcmp(cmd,"plan") && sscanf(line,"%*s %d %lld %lld %d",&a,&start,&end,&b)==4) {
            tracker.plan(a,start,end,b);
            puts("ok");
        } else if (!strcmp(cmd,"tick") && sscanf(line,"%*s %lld %d %d %d",&t,&a,&b,&c)==4) {
            tracker.tick(t,a,b,c);
            puts("ok");
        } else if (!strcmp(cmd,"peek")) {
            cell::Event e;
            if (!tracker.queue.peek(e)) puts("empty");
            else {
                e.json(json, sizeof(json));
                printf("%s %s\n", e.path(), json);
            }
        } else if (!strcmp(cmd,"ack") && sscanf(line,"%*s %55s %d",value,&a)==2) {
            puts(tracker.queue.acknowledge(value,a) ? "ok" : "retry");
        } else if (!strcmp(cmd,"status")) {
            printf("passages=%u queued=%u lost=%u\n",tracker.passages,
                   tracker.queue.count,tracker.queue.lost);
        } else if (!strcmp(cmd,"quit")) break;
        else puts("error");
        fflush(stdout);
    }
}
