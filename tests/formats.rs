use retrochipformat::{a78, ay, crt, g64, gcr, mfm, petscii, scp, tap};

#[test]
fn records_round_trip() {
    let mut data = [0; a78::Header::SIZE + 4];
    data[1..10].copy_from_slice(b"ATARI7800");
    data[0x33] = 1;
    data[0x37..0x3A].copy_from_slice(&[2, 1, 1]);
    let header = a78::Header::parse(&data).unwrap();
    assert_eq!((header.size, header.controllers), (256, [2, 1]));
    assert_eq!(header.controllers[0], a78::CONTROLLERS_LIGHTGUN);
    assert_eq!(header.tv_type & a78::TV_TYPE_PAL, 1);
    assert_eq!(header.to_bytes(), data[..a78::Header::SIZE]);
}

#[test]
fn constants_and_length_are_checked() {
    assert!(crt::Chip::parse(b"CHIP").is_none());
    assert!(crt::Chip::parse(&[0; 16]).is_none());
    let mut data = [0; tap::Header::SIZE];
    for magic in tap::Header::MAGIC {
        data[..12].copy_from_slice(&magic);
        data[16] = 7;
        assert_eq!(tap::Header::parse(&data).unwrap().length, 7);
    }
}

#[test]
fn pointers_are_signed_distances() {
    let song = ay::Song::parse(&[0xFF, 0xFE, 0, 2]).unwrap();
    assert_eq!((song.name_at, song.data_at), (-2, 2));
}

#[test]
fn track_images_have_arrays_and_constants() {
    let mut data = [0; scp::Header::SIZE];
    data[..3].copy_from_slice(b"SCP");
    data[0x10 + 4 * 167..].copy_from_slice(&[0xB0, 2, 0, 0]);
    let header = scp::Header::parse(&data).unwrap();
    assert_eq!((header.tracks[0], header.tracks[167]), (0, 0x2B0));
    assert_eq!(header.to_bytes(), data);
    assert_eq!(scp::SPLICES_TAG, *b"WRSP");
    assert!(g64::Header::parse(b"GCR-1541\x01\x54\xF8\x1E").is_none());
    assert_eq!((gcr::CODES[0], gcr::CODES[15]), (0x0A, 0x15));
    let id = mfm::Id::parse(&[0xFE, 39, 1, 10, 2, 0x12, 0x34]).unwrap();
    assert_eq!((id.mark, id.crc), (mfm::MARK_ID, 0x1234));
}

#[test]
fn petscii_reaches_both_sets() {
    let code = |petscii: u8| petscii::SCREEN_CODES[petscii as usize].unwrap() as usize;
    assert_eq!(
        (petscii::UPPER[code(0x41)], petscii::LOWER[code(0x41)]),
        ('A', 'a')
    );
    assert_eq!(
        (petscii::UPPER[code(0xFF)], petscii::LOWER[code(0xC1)]),
        ('π', 'A')
    );
    assert!(petscii::SCREEN_CODES[13].is_none());
}
