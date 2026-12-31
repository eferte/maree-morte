// Marée Mortelle : lancement depuis une application macOS (`Marée Mortelle.app`).
// Le jeu lit `assets/` et écrit `progression.dat` dans le dossier courant. Lancé par le Finder,
// ce dossier est `/`. Avant `main`, on se place donc dans
// `~/Library/Application Support/Marée Mortelle`, où un lien `assets` pointe vers les ressources
// de l'application. Lancé hors d'une application (terminal), rien ne change.
#import <Foundation/Foundation.h>
#include <unistd.h>

__attribute__((constructor)) static void bm_app_dir(void) {
    @autoreleasepool {
        NSBundle *b = [NSBundle mainBundle];
        if (![b.bundlePath.pathExtension isEqualToString:@"app"]) return;
        NSString *assets = [b.resourcePath stringByAppendingPathComponent:@"assets"];
        NSFileManager *fm = [NSFileManager defaultManager];
        NSString *sup = NSSearchPathForDirectoriesInDomains(NSApplicationSupportDirectory, NSUserDomainMask, YES).firstObject;
        NSString *dir = [sup stringByAppendingPathComponent:@"Marée Mortelle"];
        NSString *link = [dir stringByAppendingPathComponent:@"assets"];
        if (sup && [fm createDirectoryAtPath:dir withIntermediateDirectories:YES attributes:nil error:NULL]) {
            // Le lien est refait à chaque lancement : l'application a pu être déplacée.
            [fm removeItemAtPath:link error:NULL];
            if ([fm createSymbolicLinkAtPath:link withDestinationPath:assets error:NULL] && chdir(dir.fileSystemRepresentation) == 0) return;
        }
        // Dossier utilisateur inaccessible : on joue depuis les ressources, sans garantie de sauvegarde.
        (void)chdir(b.resourcePath.fileSystemRepresentation);
    }
}
