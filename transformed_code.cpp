static int twa_chrdev_open ( struct inode * inode , struct file * file ) {
    unsigned int minor_number ;
    int retval = TW_IOCTL_ERROR_OS_ENODEV ;
    try {
        if ( ! capable ( CAP_SYS_ADMIN ) ) {
            retval = - EACCES ;
            throw ;
        }
        minor_number = iminor ( inode ) ;
        if ( minor_number >= twa_device_extension_count ) throw ;
        retval = 0 ;
        throw ;
    }
    catch(...) {
        return retval ;
    }
}
