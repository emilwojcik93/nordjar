/* stage.h - see stage.c */
#pragma once
#ifdef __cplusplus
extern "C" {
#endif
int stage_open(int w, int h, int how);                 /* a stream of w x h in the app's place, fitted as `how` says (core/fit.h). 1: the filters are joined and the plane may come up.
                                                        * -1: not now, the car has its own picture up, the decoder is left alone, or the last picture is still held. 0: they do not join */
int stage_closing(void);
void stage_lift(void);                                 /* the app's place changes under a film: the plane off, stage_lay puts it where it belongs */
void stage_lay(void);                                  /* often: what else is on the page has changed, the picture makes room (core/page.h, ui_room) */
void stage_show(void);                                 /* the first picture is there: the window is opened over it */
void stage_hide(void);                                 /* the picture away and the window solid, at once. stage_close lets go of the filters */
void stage_close(void);
void stage_steady(void);                               /* often, while frames are shown: after some seconds the mark against a loop of crashes is taken back */
void stage_files(void);                                /* the thread of the files, see os.c */
int stage_crashed(void);                               /* once, at the start. 1: two runs ended with a picture up, and none since with a picture of 10 s */
int stage_cut_off(void);                               /* 1: the picture was taken away for good: the car moves, the app has left its place */
#ifdef __cplusplus
}
#endif
