import base64
import io
from unittest.mock import Mock
import pytest
from PIL import Image
from app.db import get_db
from app.listings import smart
from app.listings.photo_worker import clean
from tests.conftest import seed_user


def sample():
    buf = io.BytesIO()
    image = Image.new('RGB', (1600, 800), 'blue')
    exif = Image.Exif()
    exif[270] = 'private note'
    exif[274] = 6
    image.save(buf, 'JPEG', exif=exif)
    return buf.getvalue()


@pytest.fixture
def seller(app, auth_client, tmp_path):
    seed_user(get_db(), 1, 'Seller')
    app.config.update(UPLOAD_FOLDER=str(tmp_path), LOCAL_DEMO=False)
    return auth_client


def upload(client, raw):
    return client.post('/api/listings/draft', data={'image': (io.BytesIO(raw), 'test.jpg')})


def test_worker():
    out = io.BytesIO()
    clean(io.BytesIO(sample()), out)
    with Image.open(out) as photo:
        assert photo.size == (640, 1280)
        assert not photo.getexif()


def test_draft_and_publish(seller, monkeypatch, tmp_path):
    processed = smart.demo_photo(sample())
    monkeypatch.setattr(smart, 'process_photo', lambda raw: processed)
    suggest = Mock(return_value=smart.normalize(dict(
        title='Lamp', description='Desk lamp', characteristics=['Blue'],
        price=90, category='Furniture', condition='Good')))
    monkeypatch.setattr(smart, 'suggest', suggest)
    result = upload(seller, sample()).get_json()
    suggest.assert_called_once_with(result['photo'])
    assert base64.b64decode(result['photo'].split(',')[1]) == processed
    data = result['fields']
    assert data['condition'] == '' and 'price' not in data
    assert 'Blue' in data['description']
    assert seller.get('/api/listings').json == []
    data.update(condition='Fair', price='20', title='Edited lamp')
    data['image'] = (io.BytesIO(sample()), 'fake.jpg')
    assert seller.post('/api/listings', data=data).status_code == 400
    data['image'] = (io.BytesIO(processed), 'clean.jpg')
    assert seller.post('/api/listings', data=data).status_code == 201
    assert next(tmp_path.iterdir()).read_bytes() == processed
    assert seller.get('/api/listings?search=lamp+under+$20').json == []
    assert seller.get('/api/listings?search=lamp+under+$21&page=1').json['total'] == 1


def test_invalid_local_demo(seller, app):
    app.config['LOCAL_DEMO'] = True
    assert upload(seller, b'fake').status_code == 400
    assert upload(seller, sample()).json['fields'] == {}


def test_auth(client):
    assert upload(client, sample()).status_code == 401


def test_outages(seller, monkeypatch):
    monkeypatch.setattr(smart, 'process_photo', Mock(side_effect=RuntimeError))
    ai = Mock(side_effect=RuntimeError)
    monkeypatch.setattr(smart, 'suggest', ai)
    assert upload(seller, sample()).status_code == 503
    ai.assert_not_called()
    monkeypatch.setattr(smart, 'process_photo', smart.demo_photo)
    assert upload(seller, sample()).json['fields'] == {}

def test_daytona_cleanup(monkeypatch):
    import daytona
    monkeypatch.setenv('DAYTONA_API_KEY', 'test')
    client = Mock()
    monkeypatch.setattr(daytona, 'Daytona', Mock(return_value=client))
    box = client.v0.create.return_value
    box.process.exec.return_value.exit_code = 42
    with pytest.raises(smart.InvalidPhoto):
        smart.process_photo(b'bad')
    client.v0.delete.assert_called_once_with(box)
    box.fs.download_file.assert_not_called()


@pytest.mark.parametrize("provider", ["nosana", "qwen"])
def test_vision_request(monkeypatch, provider):
    import openai
    monkeypatch.delenv('NOSANA_API_KEY', raising=False)
    if provider == 'nosana':
        monkeypatch.delenv('QWEN_API_KEY', raising=False)
        monkeypatch.delenv('NOSANA_BASE_URL', raising=False)
        monkeypatch.setenv('NOSANA_API_KEY', 'test')
        monkeypatch.setenv('NOSANA_VISION_MODEL', 'test-vision')
    else:
        monkeypatch.setenv('QWEN_API_KEY', 'test')
    client = Mock()
    monkeypatch.setattr(openai, 'OpenAI', Mock(return_value=client))
    create = client.chat.completions.create
    reply = Mock()
    reply.message.content = '{"title":"Notebook","description":"Blue","condition":"Fair","evidence":"Torn corner","category":"Invalid","price":5}'
    create.return_value.choices = [reply]
    url = 'data:image/jpeg;base64,example'
    fields = smart.suggest(url)
    if provider == 'nosana':
        assert openai.OpenAI.call_args.kwargs['base_url'] == 'https://inference.nosana.com/v1'
        assert create.call_args.kwargs['model'] == 'test-vision'
    assert create.call_args.kwargs['messages'][0]['content'][1]['image_url']['url'] == url
    assert fields['condition'] == 'Fair' and fields['category'] == ''
    assert 'price' not in fields
