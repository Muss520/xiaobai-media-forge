"""Pure, pausable rules. Neither timers nor dialog callbacks own the score."""
import random


MODES = ('wand','ball','pairs')
TOYS = ('fish','heart','ball','paw')


class PlaySession:
    def __init__(self, mode, *, rng=None):
        if mode not in MODES:
            raise ValueError(mode)
        self.mode=mode
        self.rng=rng or random.Random()
        self.reset()

    def reset(self):
        self.score=self.moves=self.streak=self.best=0
        self.elapsed=0.
        self.active=self.paused=self.finished=False
        self.ball_elapsed=None
        self.target=False
        self.cards=list(TOYS)*2 if self.mode=='pairs' else []
        self.rng.shuffle(self.cards)
        self.matched=set()
        self.revealed=[]
        self.reveal_left=0.
        self.cursor=0

    @property
    def remaining(self):
        return max(0.,30-self.elapsed)

    @property
    def catchable(self):
        return self.ball_elapsed is not None and .6<=self.ball_elapsed<=1.15

    def start(self):
        self.reset()
        self.active=True

    def pause(self):
        if self.active and not self.finished:
            self.paused=not self.paused

    def finish(self):
        self.active=self.paused=False
        self.finished=True
        self.ball_elapsed=None
        return 'game_finish'

    def advance(self,seconds):
        if not self.active or self.paused or self.finished:
            return None
        dt=max(0.,seconds)
        self.elapsed+=dt
        if self.mode=='pairs' and self.reveal_left:
            self.reveal_left=max(0., self.reveal_left-dt)
            if not self.reveal_left:
                self.revealed.clear()
        if self.mode!='ball':
            return None
        if self.elapsed>=30:
            self.elapsed=30
            return self.finish()
        if self.ball_elapsed is not None:
            before=self.ball_elapsed
            self.ball_elapsed+=dt
            if self.ball_elapsed>1.4:
                self.ball_elapsed=None
                return self.score_event(False)
            if before<.45<=self.ball_elapsed:
                return 'bounce'
        return None

    def score_event(self, ok):
        self.moves+=1
        self.streak=self.streak+1 if ok else 0
        self.best=max(self.best,self.streak)
        if ok:
            self.score+=1
            return 'catch'
        return 'miss'

    def click(self,card=None):
        if not self.active or self.paused or self.finished:
            return None
        if self.mode=='wand':
            success=self.target
            self.target=False
            return self.score_event(success)
        if self.mode=='pairs':
            if card is None:
                card=self.cursor
            if self.reveal_left or not 0<=card<len(self.cards) or card in self.matched or card in self.revealed:
                return None
            self.cursor=card
            self.revealed.append(card)
            if len(self.revealed)==1:
                return 'flip'
            a,b=self.revealed
            if self.cards[a]==self.cards[b]:
                self.matched.update((a,b))
                self.revealed.clear()
                event=self.score_event(True)
                if len(self.matched)==len(self.cards):
                    return self.finish()
                return event
            self.reveal_left=.86
            return self.score_event(False)
        if self.ball_elapsed is None:
            self.ball_elapsed=0.
            return 'throw'
        success=self.catchable
        self.ball_elapsed=None
        return self.score_event(success)
