"""Song recognition contract; Shazam and YouTube are fixtures here."""
import array,io,math,sys,unittest,wave
from pathlib import Path
from unittest.mock import AsyncMock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
import music_recognition as music

def sound(seconds=10,rate=16000,channels=1,level=8000):
    out=io.BytesIO()
    with wave.open(out,'wb') as file:
        file.setnchannels(channels);file.setsampwidth(2);file.setframerate(rate)
        file.writeframes(array.array('h',[int(level*math.sin(i/7)) for i in range(int(seconds*rate)*channels)]).tobytes())
    return out.getvalue()

ANSWER={'track':{'key':'677742987','title':'The Brave','subtitle':'YOASOBI','url':'https://www.shazam.com/track/677742987/the-brave','genres':{'primary':'J-Pop'},
    'images':{'coverarthq':'https://is1-ssl.mzstatic.com/a/400x400cc.jpg'},'sections':[{'type':'SONG','metadata':[{'title':'アルバム','text':'The Book 3'}]}]}}
RECORDS=[{'id':'OIBODIPC_8Y','title':'YOASOBI「勇者」','author':'Ayase / YOASOBI','duration':'3:28','match':False,'score':.45}]

class MusicRecognition(unittest.TestCase):
    def setUp(self):
        music.next_request=music.blocked_until=0
        spacing=patch.object(music,'SPACING',0);spacing.start();self.addCleanup(spacing.stop)
        app=FastAPI();music.install(app,lambda:'A');self.client=TestClient(app)
    def send(self,data):return self.client.post('/music/recognize',content=data,headers={'Content-Type':'application/octet-stream'})

    def test_a_song_comes_back_with_the_record_to_play(self):
        with patch.object(music,'ask_shazam',AsyncMock(return_value=ANSWER)) as ask,patch('music_playback.recordings',return_value={'results':RECORDS}) as search:
            answer=self.send(sound()).json()
        self.assertEqual((answer['song']['title'],answer['song']['artist'],answer['song']['album']),('The Brave','YOASOBI','The Book 3'))
        self.assertEqual(answer['best'],'OIBODIPC_8Y');search.assert_called_once_with('The Brave','YOASOBI');ask.assert_awaited_once()

    def test_an_altered_version_is_offered_but_never_started(self):
        self.assertEqual(music.best([{'id':'a','match':False,'score':-.15}]),'')
        self.assertEqual(music.best([{'id':'a','match':False,'score':.45},{'id':'b','match':True,'score':.4}]),'b')

    def test_unknown_song_does_not_search_youtube(self):
        with patch.object(music,'ask_shazam',AsyncMock(return_value={'matches':[],'retryms':12000})),patch('music_playback.recordings') as search:
            self.assertEqual(self.send(sound()).json(),{'found':False,'recordings':[],'best':''})
        search.assert_not_called()

    def test_a_busy_youtube_search_still_returns_the_song(self):
        with patch.object(music,'ask_shazam',AsyncMock(return_value=ANSWER)),patch('music_playback.recordings',side_effect=HTTPException(429,'busy')):
            answer=self.send(sound()).json()
        self.assertTrue(answer['found']);self.assertEqual(answer['recordings'],[])

    def test_silence_wrong_formats_and_lengths_never_reach_shazam(self):
        with patch.object(music,'ask_shazam',AsyncMock()) as ask:
            for data in (b'',b'not a wav',sound(level=0),sound(seconds=1),sound(seconds=20),sound(rate=44100,seconds=4),sound(channels=2,seconds=4)):
                self.assertEqual(self.send(data).status_code,422)
        ask.assert_not_called()

    def test_a_shazam_refusal_is_reported_and_holds_later_requests(self):
        RateLimited=type('RateLimited',(Exception,),{})
        with patch.object(music,'ask_shazam',AsyncMock(side_effect=RateLimited())) as ask:
            first=self.send(sound());second=self.send(sound())
        self.assertEqual((first.status_code,second.status_code),(429,429));self.assertGreater(int(second.headers['retry-after']),50)
        ask.assert_awaited_once()

    def test_only_shazam_pictures_and_links_are_passed_on(self):
        odd={'track':{**ANSWER['track'],'url':'https://evil.example/','images':{'coverart':'https://evil.example/x.jpg'}}}
        found=music.song(odd);self.assertEqual((found['cover'],found['shazamUrl']),('',''))

    def test_strangers_cannot_use_it(self):
        def denied():raise HTTPException(401,'Sign in')
        app=FastAPI();music.install(app,denied)
        with patch.object(music,'ask_shazam',AsyncMock()) as ask:self.assertEqual(TestClient(app).post('/music/recognize',content=sound()).status_code,401)
        ask.assert_not_called()

if __name__=='__main__':unittest.main()
