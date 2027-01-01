#![no_std]
#![doc = include_str!("../README.md")]

pub mod a78;
pub mod ay;
pub mod cbmdos;
pub mod crt;
pub mod g64;
pub mod gcr;
pub mod imd;
pub mod kryoflux;
pub mod mfm;
pub mod nib;
pub mod p00;
pub mod p64;
pub mod petscii;
pub mod scp;
pub mod t64;
pub mod tap;
pub mod vec;
pub mod vsf;

/// The `N` bytes at `at`, which a record's own length check has shown to be there.
fn bytes<const N: usize>(data: &[u8], at: usize) -> [u8; N] {
    let mut out = [0; N];
    out.copy_from_slice(&data[at..at + N]);
    out
}

fn put(out: &mut [u8], at: usize, value: &[u8]) {
    out[at..at + value.len()].copy_from_slice(value);
}
