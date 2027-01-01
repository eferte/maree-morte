// Marée Mortelle : son sur macOS.
// Le jeu pilote le son par des commandes texte MCI (`son.blood`). Sous Windows, `mciSendStringA`
// vient de winmm. Ici, la même fonction interprète les commandes utilisées par le jeu
// et les joue avec AVFoundation :
//   open "<fichier>" type mpegvideo alias <nom>
//   play <nom> [from 0] [repeat]
//   stop <nom>
//   setaudio <nom> volume to <0..1000>
//   close <nom> | close all
#import <AVFoundation/AVFoundation.h>
#import <Foundation/Foundation.h>
#include <stdint.h>

static NSMutableDictionary<NSString *, AVAudioPlayer *> *players(void) {
    static NSMutableDictionary<NSString *, AVAudioPlayer *> *d;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ d = [NSMutableDictionary new]; });
    return d;
}

// Découpe la commande en mots ; un texte entre guillemets compte pour un seul mot.
static NSArray<NSString *> *words(const char *cmd) {
    NSMutableArray<NSString *> *out = [NSMutableArray new];
    const char *p = cmd;
    while (*p) {
        while (*p == ' ') p++;
        if (!*p) break;
        const char *start = p;
        if (*p == '"') {
            start = ++p;
            while (*p && *p != '"') p++;
        } else {
            while (*p && *p != ' ') p++;
        }
        NSString *w = [[NSString alloc] initWithBytes:start length:(NSUInteger)(p - start) encoding:NSUTF8StringEncoding];
        [out addObject:w ?: @""];
        if (*p == '"') p++;
    }
    return out;
}

uint32_t mciSendStringA(const char *cmd, char *ret, uint32_t n, uint64_t h) {
    (void)h;
    if (ret && n > 0u) ret[0] = '\0';
    if (!cmd) return 1u;
    @autoreleasepool {
        NSArray<NSString *> *w = words(cmd);
        if (w.count < 2u) return 1u;
        NSString *verb = w[0];
        // Question du jeu : « systeme mac » ne réussit avec ce code que sur Mac (winmm n'y répond pas ainsi).
        if ([verb isEqualToString:@"systeme"]) return 7777u;
        NSMutableDictionary<NSString *, AVAudioPlayer *> *all = players();
        @synchronized(all) {
            if ([verb isEqualToString:@"open"]) {
                NSUInteger ai = [w indexOfObject:@"alias"];
                if (ai == NSNotFound || ai + 1u >= w.count) return 1u;
                AVAudioPlayer *pl = [[AVAudioPlayer alloc] initWithContentsOfURL:[NSURL fileURLWithPath:w[1]] error:NULL];
                if (!pl) return 1u;
                [pl prepareToPlay];
                all[w[ai + 1u]] = pl;
                return 0u;
            }
            if ([verb isEqualToString:@"close"] && [w[1] isEqualToString:@"all"]) {
                for (AVAudioPlayer *one in all.allValues) [one stop];
                [all removeAllObjects];
                return 0u;
            }
            AVAudioPlayer *pl = all[w[1]];
            if (!pl) return 1u;
            if ([verb isEqualToString:@"close"]) {
                [pl stop];
                [all removeObjectForKey:w[1]];
                return 0u;
            }
            if ([verb isEqualToString:@"play"]) {
                if ([w containsObject:@"from"]) pl.currentTime = 0.0;
                pl.numberOfLoops = [w containsObject:@"repeat"] ? -1 : 0;
                [pl play];
                return 0u;
            }
            if ([verb isEqualToString:@"stop"]) {
                [pl stop];
                return 0u;
            }
            if ([verb isEqualToString:@"setaudio"] && w.count >= 5u) {
                float v = w.lastObject.floatValue / 1000.0f;
                pl.volume = v < 0.0f ? 0.0f : (v > 1.0f ? 1.0f : v);
                return 0u;
            }
        }
    }
    return 1u;
}
