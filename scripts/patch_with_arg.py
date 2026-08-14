import os
import sys
from shutil import copyfile
from sys import exit
from pathlib import Path
import detools
import argparse
import re

from regex import match

FILE_PATH = Path(__file__).resolve().parent
paths = (FILE_PATH / "../binaries/signed_images").resolve()
sign_patch = (FILE_PATH / "../binaries/patches/signed_patch.bin").resolve()
patch_path = str(FILE_PATH / "../binaries/patches/patch")

source_path = ''
command = "detools create_patch --compression heatshrink "
source_version = ''
target_version = ''
image_version=''
target_path = ''
ZEPHYR_BASE = os.environ['ZEPHYR_BASE']


def padded_hex(s, p):
    return '0x' + s[2:].zfill(p)


def create_patch_file(path):
    global command
    global patch_path
    global source_path
    global source_version
    global target_version
    global target_path
    source_count = 0
    target_count = 0.
    target_patch = ''

    try:
        files = os.listdir(path)
        for file_name in files:
            # print("file_name="+file_name)
            if "source_" in file_name:
                source_count += 1
            elif "target_" in file_name:
                target_count += 1
    except:
        print("file path : [\"%s\"] error!\r\n" % (path))
        input("Press any key to continue . . .")
    else:
        if (source_count != 1):
            print("Multiple source files:%d!!!\r\n" % source_count)
            input("Press any key to continue . . .")
        if (target_count != 1):
            print("Multiple target files:%d!!!\r\n" % target_count)
            input("Press any key to continue . . .")

        for file_name in files:
            if "source_" in file_name:
                source_path = os.path.normpath(os.path.join(path, file_name))
                source_version = file_name.split("_")[1].split(".bin")[0]
                # print("source file:%s  source_version:%s  source_path:%s"  %(file_name,source_version,source_path))
            elif "target_" in file_name:
                target_path = os.path.normpath(os.path.join(path, file_name))
                target_version = file_name.split("_")[1].split(".bin")[0]
                # print("target file:%s  target_version:%s  target_path:%s"  %(file_name,target_version,target_path))

        patch_path += ("_from_" + source_version + "_to_" + target_version + ".bin")

        ffrom = open(source_path, 'rb')
        fto = open(target_path, 'rb')
        fpatch = open(patch_path, 'wb+')

        detools.create_patch(ffrom, fto, fpatch, compression='heatshrink')
        ffrom.close()
        fto.close()
        fpatch.close()


def inject_hash_to_patch_file(sign_patch):
    # print("source_path:%s" %source_path)
    size = os.stat(patch_path).st_size
    f = open(patch_path, 'r+b')
    contents = f.read()
    f.seek(0)
    f.write('NEWP'.encode())
    f.write(size.to_bytes(4, byteorder='little'))
    # write source hash value to patch file
    with open(source_path, "rb") as file_obj:
        file_obj.seek(12)
        value = file_obj.read(4)
        offset = int.from_bytes(value, byteorder='little')
        print("file_size = 0X%08x\n" % (offset))
        file_obj.seek(offset + 0x800 + 0x08)
        source_hash = file_obj.read(0x20)
        print(source_hash)
        f.write(source_hash)
    # write file contents to new file
    f.write(contents)
    f.close()

def sign_patch_file(sign_path):
    inject_hash_to_patch_file(sign_patch)
    # excute signature command
    try:
        with open(sign_path, encoding='utf-8') as file_obj:
            text = eval(file_obj.read())
            sign_command = text.strip(
                '\r\n') + ' ' + patch_path + ' ' + patch_path.replace("patch_from", "signed_patch_from")
            print(sign_command)
            os.system(sign_command)
    except:
        print(
            "Please check your imgtool command: [\"%s\"]!!!\r\n" % sign_command)
        input("Press any key to continue . . .")
    else:
        # copy and rename the signed patch file , which will be used by make flash-patch command
        copyfile(patch_path.replace("patch_from",
                 "signed_patch_from"), sign_patch)

    print("\nFile copy done!\n")


def awklike(field_str, filename):
    """ A function like unix awk to split string"""
    ret = ''
    try:
        with open(filename, encoding='utf8') as file_pointer:
            for line in file_pointer:
                if field_str in line:
                    ret = line.replace(field_str, '').replace(
                        '\n', '').replace('"', '')
                    break
    except (OSError, IOError) as exp:
        print(exp)
    return ret


def sign_patch_file_by_config(build_dir, app_name, partition_manager):
    global patch_path
    global image_version

    inject_hash_to_patch_file(sign_patch)

    if os.name == 'nt':
        folder_slash = '\\'
    else:
        folder_slash = '/'

    mcuboot_key = awklike('CONFIG_BOOT_SIGNATURE_KEY_FILE=', build_dir +
                              '/mcuboot/zephyr/.config')

    # '\\' is used for Windows, '/' is used for other Operating Systems like Linux.
    if ('/' in mcuboot_key) or ('\\' in mcuboot_key):
        print('absolute path')
        # Zephyr script convert folder separator to '/'. Should do the same here no matter Windows or not.
        if folder_slash in mcuboot_key:
            mcuboot_key.replace(folder_slash, '/')
    else:
        print('relative path')
        mcuboot_key = ZEPHYR_BASE + '/../bootloader/mcuboot/' + mcuboot_key

    image_version = awklike('CONFIG_MCUBOOT_IMGTOOL_SIGN_VERSION=',
                            build_dir + f'/{app_name}/zephyr/.config')
    fw_info_offset = awklike('CONFIG_PM_PARTITION_SIZE_MCUBOOT_PAD=', build_dir +
                             '/mcuboot/zephyr/.config')
    if (partition_manager):
        pm_mcuboot_primary_size = int(awklike('PM_MCUBOOT_PRIMARY_APP_SIZE=', build_dir +
                                             '/pm.config'), 16)
        rom_fixed = ""
    else:
        dts_file = Path(build_dir + f'/{app_name}/zephyr/zephyr.dts')
        with open(dts_file, encoding='utf8') as f:
            dts = f.read()

        match = re.search(
            r"slot0_partition:\s*partition@[^{]+\{.*?"
            r"reg\s*=\s*<\s*(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)\s*>;",
            dts,
            re.DOTALL,
        )
        if match is None:
            raise ValueError("reg slot0_partition not found")
        rom_fixed_temp = int(match.group(1), 16)
        rom_fixed = f'--rom-fixed {rom_fixed_temp}'
        pm_mcuboot_primary_size = int(match.group(2), 16)

    print(f"fix_rom = {rom_fixed}")        # 0x11000
    print(f"pm_mcuboot_primary_size = 0x{pm_mcuboot_primary_size:X}")  # 0xAE000

    # patch_path = patch_path.replace("patch_from", "signed_patch_from")
    # print ('patch_path: ' + patch_path)
    # Generate net_core_app_update.bin
    os_cmd = f'{sys.executable} {ZEPHYR_BASE}/../bootloader/mcuboot/scripts/imgtool.py sign --key\
    {mcuboot_key} --pure --header-size {fw_info_offset} --align 16 --version {image_version}\
    {rom_fixed}\
    --pad-header --slot-size {pm_mcuboot_primary_size}  {patch_path}  ' + patch_path.replace("patch_from", "signed_patch_from")
    print("os_cmd: " + os_cmd)
    ret_val = os.system(os_cmd)
    if ret_val:
        raise Exception('python error: ' + str(ret_val))

def generate_dfu_zip(build_dir, app_name, partition_manager):

    global patch_path
    global image_version

    copyfile(patch_path.replace("patch_from", "signed_patch_from"), "app_update.bin")

    board = awklike('CONFIG_BOARD=', build_dir + f'/{app_name}/zephyr/.config')
    soc = awklike('CONFIG_SOC=', build_dir + f'/{app_name}/zephyr/.config')
    if (partition_manager):
        loadaddr = awklike('PM_APP_ADDRESS=', build_dir + '/pm.config')
    else:
        dts_file = Path(build_dir + f'/{app_name}/zephyr/zephyr.dts')
        with open(dts_file, encoding='utf8') as f:
            dts = f.read()

        match = re.search(
            r"slot0_partition:\s*partition@[^{]+\{.*?"
            r"reg\s*=\s*<\s*(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)\s*>;",
            dts,
            re.DOTALL,
        )
        if match is None:
            raise ValueError("reg slot0_partition not found")

        loadaddr = int(match.group(1), 16)
# generate_zip.py --bin-files C:/ncs/v3.4.0/nrf/samples/dfu/smp_svr/build/smp_svr/zephyr/zephyr.signed.bin 
# --zip-names smp_svr.signed.bin --output C:/ncs/v3.4.0/nrf/samples/dfu/smp_svr/build/dfu_application.zip 
# --name smp_svr --format-version 1 smp_svr.signed.binload_address=0x11000 smp_svr.signed.binimage_index=0 
# smp_svr.signed.binslot_index_primary=1 smp_svr.signed.binslot_index_secondary=2 
# smp_svr.signed.binversion_MCUBOOT=2.0.0+0 type=application board=nrf54l15dk soc=nrf54l15"
    os_cmd = f'{sys.executable} {ZEPHYR_BASE}/../nrf/scripts/bootloader/generate_zip.py\
    --bin-files "app_update.bin"\
    --zip-names "app_update.bin"\
    --output dfu_application.zip\
    --name {app_name}\
    load_address={loadaddr}\
    version_MCUBOOT={image_version}\
    type=application\
    board={board}\
    soc={soc}'

    ret_val = os.system(os_cmd)
    if ret_val:
        raise Exception('python error: ' + str(ret_val))
    copyfile("dfu_application.zip", build_dir + "/dfu_application.zip")
    copyfile("dfu_application.zip", Path(patch_path).resolve().parent / "dfu_application.zip")
    os.remove("app_update.bin")

if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=(
            "This script create and sign delta dfu patch  "
        ),
        allow_abbrev=False
    )
    parser.add_argument(
        "-d",
        "--build-dir",
        type=str,
        help="Assign original build folder to retrieve configs",
    )
    parser.add_argument(
        "-a",
        "--app-name",
        type=str,
        help="Assign application name to generate dfu zip file",
    )
    parser.add_argument(
        "-p",
        "--partition-manager",
        action="store_true",
        help="Assign partition manager build folder to retrieve configs",
    )

    options = parser.parse_args(args=sys.argv[1:])

    create_patch_file(paths)
    if (options.build_dir == None):
        sign_patch_file(FILE_PATH/"signature.txt")
    else:
        sign_patch_file_by_config(options.build_dir, options.app_name, options.partition_manager)

    generate_dfu_zip(options.build_dir, options.app_name, options.partition_manager)
    input("Press any key to continue . . .")
