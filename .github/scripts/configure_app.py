import os
import re
import glob
import sys
import zlib
import struct

root = os.environ.get('GRADLE_ROOT', '').strip()
app_name = os.environ.get('APP_NAME', '').strip()
package_id = os.environ.get('PACKAGE_ID', '').strip()
version_name = os.environ.get('VERSION_NAME', '').strip()
min_sdk = os.environ.get('MIN_SDK', '').strip()
orientation = os.environ.get('ORIENTATION', '').strip()
icon_colour = os.environ.get('ICON_COLOUR', '').strip()
permissions = os.environ.get('PERMISSIONS', '').strip()

if not root or not os.path.isdir(root):
    print('No Gradle project folder was found, so nothing was configured.')
    sys.exit(0)

PERMISSION_MAP = {
    'internet': ['android.permission.INTERNET'],
    'camera': ['android.permission.CAMERA'],
    'photos': ['android.permission.READ_MEDIA_IMAGES', 'android.permission.READ_EXTERNAL_STORAGE'],
    'location': ['android.permission.ACCESS_FINE_LOCATION', 'android.permission.ACCESS_COARSE_LOCATION'],
    'notifications': ['android.permission.POST_NOTIFICATIONS'],
    'microphone': ['android.permission.RECORD_AUDIO'],
    'bluetooth': ['android.permission.BLUETOOTH_CONNECT'],
}

changed = []


def read(path):
    with open(path, 'r', encoding='utf-8', errors='ignore') as handle:
        return handle.read()


def write(path, text):
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write(text)


def tidy(text):
    return re.sub(r'[^A-Za-z0-9 ._-]', '', text)


def png_chunk(tag, data):
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)


def make_icon(size, background, dot):
    centre = (size - 1) / 2.0
    radius = size * 0.26
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            dx = x - centre
            dy = y - centre
            colour = dot if (dx * dx + dy * dy) <= (radius * radius) else background
            row += bytes(colour)
        rows.append(bytes(row))
    raw = b''.join(rows)
    header = struct.pack('>IIBBBBB', size, size, 8, 2, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n'
            + png_chunk(b'IHDR', header)
            + png_chunk(b'IDAT', zlib.compress(raw, 9))
            + png_chunk(b'IEND', b''))


def apply_icon(res_dir, hex_colour):
    value = hex_colour.strip().lstrip('#')
    if len(value) != 6:
        print('::warning::The icon colour was not a six-digit colour, so the icon was left alone.')
        return False
    try:
        background = (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))
    except ValueError:
        print('::warning::The icon colour could not be read, so the icon was left alone.')
        return False
    brightness = (background[0] * 299 + background[1] * 587 + background[2] * 114) / 1000
    dot = (16, 16, 20) if brightness > 150 else (255, 255, 255)
    sizes = {'mdpi': 48, 'hdpi': 72, 'xhdpi': 96, 'xxhdpi': 144, 'xxxhdpi': 192}
    for density, size in sizes.items():
        folder = os.path.join(res_dir, 'mipmap-' + density)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'ic_launcher.png'), 'wb') as handle:
            handle.write(make_icon(size, background, dot))
    adaptive = glob.glob(os.path.join(res_dir, 'mipmap-anydpi-v26', 'ic_launcher.xml'))
    for path in adaptive:
        try:
            os.remove(path)
        except OSError:
            pass
    return True


def wanted_permissions(spec):
    wanted = set()
    if spec.strip() == '-':
        return wanted
    for key in spec.split(','):
        key = key.strip().lower()
        if not key:
            continue
        if key in PERMISSION_MAP:
            wanted.update(PERMISSION_MAP[key])
        elif key.startswith('android.permission.'):
            wanted.add(key)
    return wanted


def apply_permissions(text, spec):
    wanted = wanted_permissions(spec)

    def keep_or_drop(match):
        block = match.group(0)
        found = re.search(r'android:name="([^"]+)"', block)
        if found and found.group(1) in wanted:
            return block
        return ''

    text = re.sub(r'<uses-permission\b[^>]*?/>\s*', keep_or_drop, text)
    present = set(re.findall(r'<uses-permission[^>]*android:name="([^"]+)"', text))
    missing = [name for name in sorted(wanted) if name not in present]
    if missing:
        block = ''.join('    <uses-permission android:name="' + name + '" />\n' for name in missing)
        index = text.find('<application')
        if index != -1:
            text = text[:index] + block + text[index:]
    return text


try:
    manifests = glob.glob(os.path.join(root, '**', 'src', 'main', 'AndroidManifest.xml'), recursive=True)
    if manifests:
        path = manifests[0]
        text = read(path)
        before = text
        if app_name:
            label = tidy(app_name)
            if re.search(r'android:label="[^"]*"', text):
                text = re.sub(r'android:label="[^"]*"', 'android:label="' + label + '"', text, count=1)
            else:
                text = text.replace('<application', '<application android:label="' + label + '"', 1)
            changed.append('name')
        if orientation in ('portrait', 'landscape', 'any'):
            if re.search(r'android:screenOrientation="[^"]*"', text):
                text = re.sub(r'android:screenOrientation="[^"]*"', 'android:screenOrientation="' + orientation + '"', text, count=1)
            else:
                text = text.replace('<activity', '<activity android:screenOrientation="' + orientation + '"', 1)
            changed.append('orientation')
        if icon_colour:
            res_dir = os.path.join(os.path.dirname(path), 'res')
            try:
                if apply_icon(res_dir, icon_colour):
                    if re.search(r'android:icon="[^"]*"', text):
                        text = re.sub(r'android:icon="[^"]*"', 'android:icon="@mipmap/ic_launcher"', text, count=1)
                    else:
                        text = text.replace('<application', '<application android:icon="@mipmap/ic_launcher"', 1)
                    if re.search(r'android:roundIcon="[^"]*"', text):
                        text = re.sub(r'android:roundIcon="[^"]*"', 'android:roundIcon="@mipmap/ic_launcher"', text, count=1)
                    changed.append('icon')
            except Exception as icon_error:
                print('::warning::The icon could not be drawn: ' + str(icon_error))
        if permissions:
            try:
                text = apply_permissions(text, permissions)
                changed.append('permissions')
            except Exception as permission_error:
                print('::warning::The permissions could not be set: ' + str(permission_error))
        if text != before:
            write(path, text)
            print('Updated ' + path)

    gradles = glob.glob(os.path.join(root, '**', 'build.gradle'), recursive=True)
    gradles = gradles + glob.glob(os.path.join(root, '**', 'build.gradle.kts'), recursive=True)
    target = ''
    for candidate in gradles:
        if 'com.android.application' in read(candidate):
            target = candidate
            break

    if target:
        text = read(target)
        before = text
        assign = ' = ' if target.endswith('.kts') else ' '
        if package_id and 'applicationId' in text:
            text = re.sub(r'applicationId\s*[= ]\s*"[^"]*"', 'applicationId' + assign + '"' + package_id + '"', text, count=1)
            changed.append('package id')
        if version_name and 'versionName' in text:
            text = re.sub(r'versionName\s*[= ]\s*"[^"]*"', 'versionName' + assign + '"' + version_name + '"', text, count=1)
            changed.append('version')
        if min_sdk and 'minSdk' in text:
            text = re.sub(r'minSdk(?:Version)?\s*[= ]\s*\d+', 'minSdk' + assign + min_sdk, text, count=1)
            changed.append('minimum Android version')
        if text != before:
            write(target, text)
            print('Updated ' + target)

    if changed:
        print('::notice::Configuration applied: ' + ', '.join(changed))
    else:
        print('::notice::No configuration changes were needed.')
except Exception as error:
    print('::warning::The app configuration could not be applied: ' + str(error))
